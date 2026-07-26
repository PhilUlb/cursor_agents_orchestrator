#!/usr/bin/env python3
"""Safely apply a reviewed ChatGPT Pro orchestrator bundle to a repository."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import zipfile
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, cast


MANIFEST_NAME = "_bundle_manifest.json"
BUNDLE_FORMAT_VERSION = 1
BUNDLE_TYPE = "cursor-work-package-project-layer"
MAX_MANIFEST_BYTES = 1_000_000
MAX_FILE_BYTES = 10_000_000
MAX_TOTAL_BYTES = 100_000_000
EXACT_ADD_PATHS = {
    PurePosixPath("AGENTS.md"),
    PurePosixPath("docs/source/README.md"),
    PurePosixPath(
        ".tools/work-package-orchestrator/config/orchestrator.json"
    ),
    PurePosixPath(
        ".tools/work-package-orchestrator/config/work-package-prompt.md"
    ),
}
ARCHITECTURE_ROOT = PurePosixPath("docs/architecture")
WORK_PACKAGE_ROOT = PurePosixPath("docs/work-packages")
REQUIRED_COMPLETE_ADD_PATHS = frozenset(
    {
        PurePosixPath("AGENTS.md"),
        PurePosixPath("docs/source/README.md"),
        PurePosixPath("docs/architecture/decisions.md"),
        PurePosixPath("docs/architecture/domain-model.md"),
        PurePosixPath("docs/architecture/target-architecture.md"),
        PurePosixPath("docs/work-packages/README.md"),
        PurePosixPath("docs/work-packages/manifest.yaml"),
    }
)
WORK_PACKAGE_FILENAME_PATTERN = re.compile(r"^WP-\d{3,}-.+\.md$")
PLACEHOLDER_MARKERS: dict[PurePosixPath, tuple[str, ...]] = {
    PurePosixPath("AGENTS.md"): (
        "Replace this section with the actual project's rules",
    ),
    PurePosixPath("docs/source/README.md"): (
        "Planning template. Replace this file",
        "| 1 | TODO | `path/to/source` | TODO | TODO |",
    ),
    PurePosixPath("docs/architecture/decisions.md"): (
        "Planning template. Replace the placeholder content",
        "| ADR-001 | TODO |",
    ),
    PurePosixPath("docs/architecture/domain-model.md"): (
        "Planning template. Replace this file",
        "TODO: Add the project-specific model",
    ),
    PurePosixPath("docs/architecture/target-architecture.md"): (
        "Planning template. Replace this file",
        "TODO: Describe the end-to-end control and data flow",
    ),
    PurePosixPath("docs/work-packages/README.md"): (
        "The included example is disabled and must be replaced",
    ),
}
WORK_PACKAGE_PLACEHOLDER_MARKERS = (
    "Example package — replace before execution",
    "WP-NNN",
    "replace-with-project-command",
    "path/to/file",
)


class BundleError(RuntimeError):
    """Raised when a project bundle is invalid or cannot be applied safely."""


class UserAbort(BundleError):
    """Raised when the user declines an interactive gate."""


@dataclass(frozen=True, slots=True)
class BundleManifest:
    """Validated metadata and paths from the bundle manifest."""

    format_version: int
    bundle_type: str
    add_or_replace: tuple[PurePosixPath, ...]
    delete: tuple[PurePosixPath, ...]


@dataclass(frozen=True, slots=True)
class BundleValidationIssue:
    """One deterministic complete-bundle validation finding."""

    code: str
    message: str
    remediation: str


@dataclass(frozen=True, slots=True)
class PathFingerprint:
    """Stable identity for an absent path, regular file, or symbolic link."""

    kind: str
    value: str


@dataclass(frozen=True, slots=True)
class BundlePlanItem:
    """One concrete repository modification."""

    action: str
    relative_path: PurePosixPath
    target_path: Path
    expected_fingerprint: PathFingerprint | None


@dataclass(frozen=True, slots=True)
class BundlePlan:
    """Complete reviewed plan for applying one project bundle."""

    bundle_path: Path
    target_root: Path
    items: tuple[BundlePlanItem, ...]


@dataclass(slots=True)
class RollbackJournal:
    """Backups and paths required for best-effort transaction rollback."""

    backups: list[tuple[Path, Path]]
    new_paths: list[Path]
    created_directories: list[Path]


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description=(
            "Validate and apply project_orchestrator_bundle.zip without allowing "
            "changes outside the project-specific orchestrator paths."
        )
    )
    parser.add_argument(
        "bundle",
        type=Path,
        help="Path to project_orchestrator_bundle.zip.",
    )
    parser.add_argument(
        "--target",
        type=Path,
        help=(
            "Target repository. Defaults to the repository containing this script."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and display the exact plan without changing files.",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Apply the displayed plan without the final confirmation prompt.",
    )
    parser.add_argument(
        "--allow-non-git",
        action="store_true",
        help="Allow a target without a .git file or directory.",
    )
    return parser.parse_args(argv)


def repository_root_from_script(script_path: Path | None = None) -> Path:
    """Return the repository root containing the namespaced tool."""
    resolved_script = (script_path or Path(__file__)).resolve()
    return resolved_script.parents[2]


def path_lexists(path: Path) -> bool:
    """Return True for regular paths and broken symbolic links."""
    return os.path.lexists(path)


def prompt_yes_no(
    prompt: str,
    *,
    input_fn: Callable[[str], str] = input,
) -> bool:
    """Prompt until the user gives a yes/no response."""
    while True:
        answer = input_fn(prompt + " [y/N] ").strip().lower()
        if not answer or answer in {"n", "no"}:
            return False
        if answer in {"y", "yes"}:
            return True
        print("Please enter y or n.")


def normalize_manifest_path(raw_path: str) -> PurePosixPath:
    """Validate one portable repository-relative manifest path."""
    if (
        not raw_path
        or "\x00" in raw_path
        or "\\" in raw_path
        or raw_path.startswith("/")
    ):
        raise BundleError(f"Invalid repository-relative path: {raw_path!r}")
    path = PurePosixPath(raw_path)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise BundleError(f"Unsafe repository-relative path: {raw_path!r}")
    if path.as_posix() != raw_path:
        raise BundleError(f"Path is not normalized POSIX form: {raw_path!r}")
    return path


def is_architecture_markdown_path(path: PurePosixPath) -> bool:
    """Return whether a path is a direct Markdown child of docs/architecture."""
    return (
        path.parent == ARCHITECTURE_ROOT
        and path.suffix == ".md"
        and path.name != ".md"
    )


def is_work_package_path(path: PurePosixPath) -> bool:
    """Return whether a path is a descendant of docs/work-packages."""
    return path != WORK_PACKAGE_ROOT and path.is_relative_to(WORK_PACKAGE_ROOT)


def is_allowed_add_path(path: PurePosixPath) -> bool:
    """Return whether the bundle may add or replace this planning file."""
    return (
        path in EXACT_ADD_PATHS
        or is_architecture_markdown_path(path)
        or is_work_package_path(path)
    )


def is_allowed_delete_path(path: PurePosixPath) -> bool:
    """Allow deletion only for direct superseded WP Markdown files."""
    return (
        path.parent == WORK_PACKAGE_ROOT
        and path.suffix == ".md"
        and path.name.startswith("WP-")
    )


def parse_string_list(data: dict[str, Any], key: str) -> tuple[PurePosixPath, ...]:
    """Read and normalize a manifest path list."""
    raw_value = data.get(key)
    if not isinstance(raw_value, list) or not all(
        isinstance(item, str) for item in raw_value
    ):
        raise BundleError(f"{MANIFEST_NAME}.{key} must be a string list.")
    paths = tuple(normalize_manifest_path(item) for item in cast(list[str], raw_value))
    if len(set(paths)) != len(paths):
        raise BundleError(f"{MANIFEST_NAME}.{key} contains duplicate paths.")
    return paths


def load_bundle_manifest(archive: zipfile.ZipFile) -> BundleManifest:
    """Load and validate the bundle manifest and its allowlisted paths."""
    archive_entries = archive.infolist()
    entries = [info for info in archive_entries if info.filename == MANIFEST_NAME]
    if not entries:
        nested_entries = sorted(
            info.filename
            for info in archive_entries
            if info.filename.endswith("/" + MANIFEST_NAME)
        )
        if nested_entries:
            raise BundleError(
                f"{MANIFEST_NAME} is nested instead of being at ZIP root: "
                f"{nested_entries}. Remove the enclosing wrapper directory and "
                "rebuild the ZIP as a repository-relative overlay."
            )
        raise BundleError(f"Bundle is missing {MANIFEST_NAME} at ZIP root.")
    if len(entries) > 1:
        raise BundleError(
            f"Bundle contains {len(entries)} duplicate {MANIFEST_NAME} entries at "
            "ZIP root; exactly one is required."
        )
    manifest_info = entries[0]
    if manifest_info.is_dir() or manifest_info.file_size > MAX_MANIFEST_BYTES:
        raise BundleError(f"Invalid or oversized {MANIFEST_NAME}.")
    try:
        raw_manifest: object = json.loads(
            archive.read(manifest_info).decode("utf-8")
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise BundleError(f"Invalid UTF-8 JSON in {MANIFEST_NAME}: {error}") from error
    if not isinstance(raw_manifest, dict):
        raise BundleError(f"{MANIFEST_NAME} must contain a JSON object.")
    data = cast(dict[str, Any], raw_manifest)
    expected_keys = {
        "format_version",
        "bundle_type",
        "add_or_replace",
        "delete",
    }
    if set(data) != expected_keys:
        raise BundleError(
            f"{MANIFEST_NAME} must contain exactly: "
            "format_version, bundle_type, add_or_replace, delete."
        )
    format_version = data.get("format_version")
    if format_version != BUNDLE_FORMAT_VERSION:
        raise BundleError(
            f"{MANIFEST_NAME}.format_version must be {BUNDLE_FORMAT_VERSION}."
        )
    bundle_type = data.get("bundle_type")
    if bundle_type != BUNDLE_TYPE:
        raise BundleError(
            f"{MANIFEST_NAME}.bundle_type must be {BUNDLE_TYPE!r}."
        )

    add_paths = parse_string_list(data, "add_or_replace")
    delete_paths = parse_string_list(data, "delete")
    disallowed_adds = [path for path in add_paths if not is_allowed_add_path(path)]
    if disallowed_adds:
        raise BundleError(f"Disallowed add/replace path(s): {disallowed_adds}")
    disallowed_deletes = [
        path for path in delete_paths if not is_allowed_delete_path(path)
    ]
    if disallowed_deletes:
        raise BundleError(f"Disallowed delete path(s): {disallowed_deletes}")
    overlap = sorted(set(add_paths).intersection(delete_paths), key=str)
    if overlap:
        raise BundleError(f"Paths cannot be both added and deleted: {overlap}")
    return BundleManifest(
        BUNDLE_FORMAT_VERSION, BUNDLE_TYPE, add_paths, delete_paths
    )


def is_zip_symlink(info: zipfile.ZipInfo) -> bool:
    """Return whether a ZIP entry encodes a symbolic link."""
    mode = (info.external_attr >> 16) & 0o170000
    return mode == stat.S_IFLNK


def validate_archive_entries(
    archive: zipfile.ZipFile,
    manifest: BundleManifest,
) -> dict[PurePosixPath, zipfile.ZipInfo]:
    """Reject duplicate, unexpected, encrypted, symlinked, or oversized entries."""
    files: dict[PurePosixPath, zipfile.ZipInfo] = {}
    total_size = 0
    seen_names: set[str] = set()

    for info in archive.infolist():
        if info.filename in seen_names:
            raise BundleError(f"Duplicate ZIP entry: {info.filename}")
        seen_names.add(info.filename)
        if info.flag_bits & 0x1:
            raise BundleError(
                f"Encrypted ZIP entries are not supported: {info.filename}"
            )
        if info.filename == MANIFEST_NAME:
            continue
        if info.is_dir():
            directory_name = info.filename.rstrip("/")
            if directory_name:
                directory = normalize_manifest_path(directory_name)
                if not any(
                    path != directory and path.is_relative_to(directory)
                    for path in manifest.add_or_replace
                ):
                    raise BundleError(
                        f"Unexpected directory entry in bundle: {directory}"
                    )
            continue
        if is_zip_symlink(info):
            raise BundleError(
                f"Symbolic links are not allowed in bundles: {info.filename}"
            )

        path = normalize_manifest_path(info.filename)
        if path not in manifest.add_or_replace:
            raise BundleError(f"Unexpected payload file not listed in manifest: {path}")
        if info.file_size > MAX_FILE_BYTES:
            raise BundleError(f"Bundle file exceeds {MAX_FILE_BYTES} bytes: {path}")
        total_size += info.file_size
        if total_size > MAX_TOTAL_BYTES:
            raise BundleError(f"Bundle payload exceeds {MAX_TOTAL_BYTES} bytes.")
        files[path] = info

    missing = sorted(set(manifest.add_or_replace).difference(files), key=str)
    if missing:
        raise BundleError(f"Manifest add/replace files missing from ZIP: {missing}")

    for path, info in files.items():
        try:
            archive.read(info).decode("utf-8")
        except UnicodeDecodeError as error:
            raise BundleError(f"Bundle payload must be UTF-8 text: {path}") from error
    return files


def is_real_work_package_path(path: PurePosixPath) -> bool:
    """Return whether a payload path is one direct, non-placeholder WP file."""
    return (
        path.parent == WORK_PACKAGE_ROOT
        and WORK_PACKAGE_FILENAME_PATTERN.fullmatch(path.name) is not None
        and path.name != "WP-001-example.md"
    )


def read_payload_text(
    archive: zipfile.ZipFile,
    files: dict[PurePosixPath, zipfile.ZipInfo],
    path: PurePosixPath,
) -> str:
    """Read one already validated UTF-8 payload file."""
    return archive.read(files[path]).decode("utf-8")


def format_validation_issues(
    issues: Sequence[BundleValidationIssue],
) -> str:
    """Render complete-bundle findings for direct manual or LLM-assisted repair."""
    lines = [
        f"Complete bundle validation found {len(issues)} issue(s):",
    ]
    for issue in issues:
        lines.append(f"[{issue.code}] {issue.message}")
        lines.append(f"  Fix: {issue.remediation}")
    return "\n".join(lines)


def validate_complete_bundle(
    archive: zipfile.ZipFile,
    manifest: BundleManifest,
    files: dict[PurePosixPath, zipfile.ZipInfo],
    target_root: Path,
) -> tuple[BundleValidationIssue, ...]:
    """Validate the complete ChatGPT Pro planning-layer handoff contract."""
    issues: list[BundleValidationIssue] = []
    add_paths = set(manifest.add_or_replace)
    delete_paths = set(manifest.delete)

    missing_required = sorted(
        REQUIRED_COMPLETE_ADD_PATHS.difference(add_paths),
        key=str,
    )
    if missing_required:
        issues.append(
            BundleValidationIssue(
                "BUNDLE-COMPLETE-001",
                "Required project-planning payload files are missing: "
                + ", ".join(path.as_posix() for path in missing_required),
                "Add every listed file to the ZIP and to "
                f"{MANIFEST_NAME}.add_or_replace.",
            )
        )

    nested_wp_files = sorted(
        (
            path
            for path in add_paths
            if path.name.startswith("WP-")
            and path.suffix == ".md"
            and path.parent != WORK_PACKAGE_ROOT
        ),
        key=str,
    )
    if nested_wp_files:
        issues.append(
            BundleValidationIssue(
                "BUNDLE-COMPLETE-002",
                "Work-package Markdown files must be direct children of "
                "docs/work-packages: "
                + ", ".join(path.as_posix() for path in nested_wp_files),
                "Move each WP-NNN-<slug>.md file directly below "
                "docs/work-packages and update both manifests.",
            )
        )

    work_package_paths = sorted(
        (path for path in add_paths if is_real_work_package_path(path)),
        key=str,
    )
    if not work_package_paths:
        issues.append(
            BundleValidationIssue(
                "BUNDLE-COMPLETE-003",
                "The bundle contains no real WP-NNN-<slug>.md work package.",
                "Create at least one direct work-package Markdown file, list it in "
                "docs/work-packages/manifest.yaml, and add it to add_or_replace.",
            )
        )

    placeholder_path = PurePosixPath("docs/work-packages/WP-001-example.md")
    if placeholder_path in add_paths:
        issues.append(
            BundleValidationIssue(
                "BUNDLE-COMPLETE-004",
                "The disabled WP-001 example is included as payload.",
                "Remove docs/work-packages/WP-001-example.md from the ZIP and "
                "add_or_replace; list it under delete when it exists in the "
                "input repo.",
            )
        )

    target_wp_root = target_root.joinpath(*WORK_PACKAGE_ROOT.parts)
    existing_wp_paths: set[PurePosixPath] = set()
    if target_wp_root.is_dir() and not target_wp_root.is_symlink():
        for candidate in target_wp_root.iterdir():
            if (
                candidate.is_file()
                and candidate.name.startswith("WP-")
                and candidate.suffix == ".md"
            ):
                existing_wp_paths.add(WORK_PACKAGE_ROOT / candidate.name)
    stale_wp_paths = sorted(
        existing_wp_paths.difference(work_package_paths).difference(delete_paths),
        key=str,
    )
    if stale_wp_paths:
        issues.append(
            BundleValidationIssue(
                "BUNDLE-COMPLETE-005",
                "Existing work-package files would remain stale after import: "
                + ", ".join(path.as_posix() for path in stale_wp_paths),
                "Add each superseded WP path to _bundle_manifest.json.delete, or "
                "include its replacement at the same path in add_or_replace.",
            )
        )

    for required_path, markers in PLACEHOLDER_MARKERS.items():
        if required_path not in files:
            continue
        content = read_payload_text(archive, files, required_path)
        if len(content.strip()) < 80:
            issues.append(
                BundleValidationIssue(
                    "BUNDLE-CONTENT-001",
                    f"Required file is implausibly short: {required_path.as_posix()}",
                    "Return substantive project-specific content rather than an empty "
                    "or stub file.",
                )
            )
        matched = [marker for marker in markers if marker in content]
        if matched:
            issues.append(
                BundleValidationIssue(
                    "BUNDLE-CONTENT-002",
                    f"Generic skeleton placeholder text remains in "
                    f"{required_path.as_posix()}: {matched!r}",
                    "Replace the template content with project-specific planning text.",
                )
            )

    for wp_path in work_package_paths:
        content = read_payload_text(archive, files, wp_path)
        if len(content.strip()) < 500:
            issues.append(
                BundleValidationIssue(
                    "BUNDLE-WP-001",
                    f"Work package is implausibly short: {wp_path.as_posix()}",
                    "Return a complete independently executable package with "
                    "contracts, tests, verification commands, acceptance criteria, "
                    "and report path.",
                )
            )
        matched = [
            marker for marker in WORK_PACKAGE_PLACEHOLDER_MARKERS if marker in content
        ]
        if matched:
            issues.append(
                BundleValidationIssue(
                    "BUNDLE-WP-002",
                    f"Template marker(s) remain in {wp_path.as_posix()}: {matched!r}",
                    "Replace every template marker with project-specific content.",
                )
            )

    config_path = PurePosixPath(
        ".tools/work-package-orchestrator/config/orchestrator.json"
    )
    if config_path in files:
        try:
            parsed_config: object = json.loads(
                read_payload_text(archive, files, config_path)
            )
        except json.JSONDecodeError as error:
            issues.append(
                BundleValidationIssue(
                    "BUNDLE-CONFIG-001",
                    f"Invalid JSON in {config_path.as_posix()}: {error}",
                    "Return syntactically valid UTF-8 JSON containing one object.",
                )
            )
        else:
            if not isinstance(parsed_config, dict):
                issues.append(
                    BundleValidationIssue(
                        "BUNDLE-CONFIG-002",
                        f"{config_path.as_posix()} must contain a JSON object.",
                        "Replace the top-level value with the orchestrator config "
                        "object.",
                    )
                )

    return tuple(issues)


def require_complete_bundle(
    archive: zipfile.ZipFile,
    manifest: BundleManifest,
    files: dict[PurePosixPath, zipfile.ZipInfo],
    target_root: Path,
) -> None:
    """Raise one actionable error when the complete handoff contract is violated."""
    issues = validate_complete_bundle(archive, manifest, files, target_root)
    if issues:
        raise BundleError(format_validation_issues(issues))


def ensure_git_target(target_root: Path, *, allow_non_git: bool) -> None:
    """Require an explicit override before targeting a non-Git directory."""
    if not target_root.is_dir():
        raise BundleError(f"Target directory does not exist: {target_root}")
    if path_lexists(target_root / ".git") or allow_non_git:
        return
    raise BundleError(
        f"Target {target_root} does not contain .git. "
        "Re-run with --allow-non-git to approve this explicitly."
    )


def target_path_for(target_root: Path, relative_path: PurePosixPath) -> Path:
    """Map a validated POSIX path to the local target repository."""
    return target_root.joinpath(*relative_path.parts)


def ensure_safe_ancestors(target_root: Path, target_path: Path) -> None:
    """Reject symlinked parent directories that could escape the target root."""
    relative = target_path.relative_to(target_root)
    current = target_root
    for part in relative.parts[:-1]:
        current = current / part
        if current.is_symlink():
            raise BundleError(f"Managed path has a symlinked parent: {current}")
        if path_lexists(current) and not current.is_dir():
            raise BundleError(f"Managed path has a non-directory parent: {current}")


def fingerprint_path(path: Path) -> PathFingerprint | None:
    """Hash a managed file or link so dry-run assumptions remain enforceable."""
    if not path_lexists(path):
        return None
    if path.is_symlink():
        return PathFingerprint("symlink", os.readlink(path))
    if not path.is_file():
        raise BundleError(f"Managed bundle path is not a file or symlink: {path}")

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return PathFingerprint("file", digest.hexdigest())


def create_plan(
    bundle_path: Path,
    target_root: Path,
    manifest: BundleManifest,
) -> BundlePlan:
    """Create the exact add, replace, and delete plan."""
    items: list[BundlePlanItem] = []
    for relative_path in manifest.add_or_replace:
        target_path = target_path_for(target_root, relative_path)
        ensure_safe_ancestors(target_root, target_path)
        expected_fingerprint = fingerprint_path(target_path)
        action = "REPLACE" if expected_fingerprint is not None else "ADD"
        items.append(
            BundlePlanItem(
                action=action,
                relative_path=relative_path,
                target_path=target_path,
                expected_fingerprint=expected_fingerprint,
            )
        )
    for relative_path in manifest.delete:
        target_path = target_path_for(target_root, relative_path)
        ensure_safe_ancestors(target_root, target_path)
        expected_fingerprint = fingerprint_path(target_path)
        action = (
            "DELETE"
            if expected_fingerprint is not None
            else "DELETE-MISSING"
        )
        items.append(
            BundlePlanItem(
                action=action,
                relative_path=relative_path,
                target_path=target_path,
                expected_fingerprint=expected_fingerprint,
            )
        )
    return BundlePlan(
        bundle_path=bundle_path,
        target_root=target_root,
        items=tuple(items),
    )


def print_plan(plan: BundlePlan) -> None:
    """Display every file the bundle will add, replace, delete, or leave absent."""
    print("\nProject bundle dry run")
    print(f"Bundle: {plan.bundle_path}")
    print(f"Target: {plan.target_root}")
    if not plan.items:
        print("  NO CHANGES")
    for item in plan.items:
        print(f"  {item.action:<14} {item.relative_path.as_posix()}")
    print("\nNo repository path outside this list will be changed.")


def remove_path(path: Path) -> None:
    """Remove a file, directory, or symbolic link if it exists."""
    if not path_lexists(path):
        return
    if path.is_symlink() or path.is_file():
        path.unlink()
    else:
        shutil.rmtree(path)


def copy_path(source: Path, target: Path) -> None:
    """Copy one file or symlink for transaction backup."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.is_symlink():
        target.symlink_to(os.readlink(source), target_is_directory=source.is_dir())
    elif source.is_file():
        shutil.copy2(source, target)
    else:
        raise BundleError(f"Expected file or symlink for backup: {source}")


def create_missing_parents(
    target_root: Path,
    parent: Path,
    journal: RollbackJournal,
) -> None:
    """Create missing parent directories and record only those created here."""
    missing: list[Path] = []
    current = parent
    while current != target_root and not path_lexists(current):
        missing.append(current)
        current = current.parent
    if current != target_root and (current.is_symlink() or not current.is_dir()):
        raise BundleError(f"Cannot create bundle path below: {current}")
    for directory in reversed(missing):
        directory.mkdir()
        journal.created_directories.append(directory)


def paths_match_snapshot(target: Path, snapshot: Path) -> bool:
    """Return whether a managed path still matches its preflight snapshot."""
    if not path_lexists(target) or not path_lexists(snapshot):
        return False
    if target.is_symlink() or snapshot.is_symlink():
        return (
            target.is_symlink()
            and snapshot.is_symlink()
            and os.readlink(target) == os.readlink(snapshot)
        )
    if not target.is_file() or not snapshot.is_file():
        return False
    if target.stat().st_size != snapshot.stat().st_size:
        return False
    with target.open("rb") as target_handle, snapshot.open("rb") as snapshot_handle:
        while True:
            target_chunk = target_handle.read(1024 * 1024)
            snapshot_chunk = snapshot_handle.read(1024 * 1024)
            if target_chunk != snapshot_chunk:
                return False
            if not target_chunk:
                return True


def write_new_file_exclusive(target: Path, payload: bytes) -> None:
    """Create one new payload file without replacing a concurrently created path."""
    created = False
    try:
        with target.open("xb") as handle:
            created = True
            handle.write(payload)
    except FileExistsError as error:
        raise BundleError(
            f"Target changed after the dry run; refusing to replace {target}."
        ) from error
    except Exception:
        if created:
            with suppress(OSError):
                remove_path(target)
        raise


def rollback(journal: RollbackJournal) -> None:
    """Best-effort restoration after a failed bundle application."""
    for path in reversed(journal.new_paths):
        with suppress(OSError):
            remove_path(path)
    for target, backup in reversed(journal.backups):
        with suppress(OSError, BundleError):
            remove_path(target)
            copy_path(backup, target)
    for directory in reversed(journal.created_directories):
        with suppress(OSError):
            if directory.is_dir() and not any(directory.iterdir()):
                directory.rmdir()


def rollback_mismatches(plan: BundlePlan) -> tuple[PurePosixPath, ...]:
    """Return managed paths that do not match their pre-apply fingerprints."""
    mismatches: list[PurePosixPath] = []
    for item in plan.items:
        try:
            current = fingerprint_path(item.target_path)
        except BundleError:
            mismatches.append(item.relative_path)
            continue
        if current != item.expected_fingerprint:
            mismatches.append(item.relative_path)
    return tuple(mismatches)


def apply_plan(
    plan: BundlePlan,
    archive: zipfile.ZipFile,
    files: dict[PurePosixPath, zipfile.ZipInfo],
    *,
    post_apply_validation: Callable[[], None] | None = None,
) -> None:
    """Apply a bundle transaction and roll back if its final validator fails."""
    with tempfile.TemporaryDirectory(prefix="wp-project-bundle-backup-") as temp_dir:
        backup_root = Path(temp_dir)
        snapshots: dict[Path, Path] = {}
        journal = RollbackJournal([], [], [])
        try:
            for index, item in enumerate(plan.items):
                ensure_safe_ancestors(plan.target_root, item.target_path)
                current_fingerprint = fingerprint_path(item.target_path)
                if current_fingerprint != item.expected_fingerprint:
                    raise BundleError(
                        "Target changed after the dry run; refusing to apply "
                        f"{item.relative_path}."
                    )
                if current_fingerprint is None:
                    continue
                backup = backup_root / f"item-{index}"
                copy_path(item.target_path, backup)
                snapshots[item.target_path] = backup

            for item in plan.items:
                ensure_safe_ancestors(plan.target_root, item.target_path)

                if item.action == "DELETE-MISSING":
                    if path_lexists(item.target_path):
                        raise BundleError(
                            "Target changed after the dry run; refusing to delete "
                            f"{item.relative_path}."
                        )
                    continue

                if item.action == "DELETE":
                    snapshot = snapshots[item.target_path]
                    if not paths_match_snapshot(item.target_path, snapshot):
                        raise BundleError(
                            "Target changed after the dry run; refusing to delete "
                            f"{item.relative_path}."
                        )
                    journal.backups.append((item.target_path, snapshot))
                    remove_path(item.target_path)
                    continue

                info = files[item.relative_path]
                payload = archive.read(info)
                create_missing_parents(
                    plan.target_root,
                    item.target_path.parent,
                    journal,
                )

                if item.action == "ADD":
                    write_new_file_exclusive(item.target_path, payload)
                    journal.new_paths.append(item.target_path)
                    continue

                snapshot = snapshots[item.target_path]
                if not paths_match_snapshot(item.target_path, snapshot):
                    raise BundleError(
                        "Target changed after the dry run; refusing to replace "
                        f"{item.relative_path}."
                    )
                temporary = item.target_path.with_name(
                    f".{item.target_path.name}.bundle-tmp-{os.getpid()}"
                )
                if path_lexists(temporary):
                    raise BundleError(
                        f"Temporary bundle path already exists: {temporary}"
                    )
                try:
                    temporary.write_bytes(payload)
                    journal.backups.append((item.target_path, snapshot))
                    os.replace(temporary, item.target_path)
                finally:
                    if path_lexists(temporary):
                        remove_path(temporary)

            if post_apply_validation is not None:
                post_apply_validation()
        except Exception as error:
            rollback(journal)
            mismatches = rollback_mismatches(plan)
            if mismatches:
                formatted = ", ".join(path.as_posix() for path in mismatches)
                raise BundleError(
                    "Bundle application failed and rollback could not fully restore: "
                    f"{formatted}. Original error: {error}"
                ) from error
            raise


def main(
    argv: Sequence[str] | None = None,
    *,
    input_fn: Callable[[str], str] = input,
) -> int:
    """Validate, preview, and optionally apply a project bundle."""
    args = parse_args(argv)
    bundle_path = args.bundle.expanduser().resolve()
    target_root = (
        args.target.expanduser().resolve()
        if args.target is not None
        else repository_root_from_script()
    )

    try:
        if not bundle_path.is_file():
            raise BundleError(f"Bundle ZIP does not exist: {bundle_path}")
        ensure_git_target(target_root, allow_non_git=args.allow_non_git)
        with zipfile.ZipFile(bundle_path) as archive:
            manifest = load_bundle_manifest(archive)
            files = validate_archive_entries(archive, manifest)
            plan = create_plan(bundle_path, target_root, manifest)
            print_plan(plan)
            if args.dry_run:
                print("\nDry run complete. No files were changed.")
                return 0
            if not args.yes and not prompt_yes_no(
                "\nApply exactly this reviewed project bundle?",
                input_fn=input_fn,
            ):
                raise UserAbort("Final confirmation declined; no files were changed.")
            apply_plan(plan, archive, files)
        print("\nProject orchestrator bundle applied successfully.")
        print("Next: run the orchestrator validation command from the README.")
        return 0
    except UserAbort as error:
        print(f"ABORTED: {error}", file=sys.stderr)
        return 2
    except (
        BundleError,
        OSError,
        ValueError,
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
    ) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
