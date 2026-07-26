#!/usr/bin/env python3
"""Apply the dual-use work-package orchestrator skeleton to another repository.

The installer is deliberately dependency-free so it can run with any Python 3.10+
interpreter before uv or the Cursor CLI are installed.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass
from enum import Enum
from pathlib import Path


PAYLOAD_PATHS: tuple[Path, ...] = (
    Path(".tools"),
    Path(".agent-state"),
    Path("AGENTS.md"),
    Path("import_chatgpt_bundle.py"),
    Path("docs/source/README.md"),
    Path("docs/architecture"),
    Path("docs/work-packages"),
    Path("README.md"),
    Path("LICENSE"),
    Path(".gitignore"),
)

IGNORED_NAMES: frozenset[str] = frozenset(
    {
        ".DS_Store",
        ".git",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".venv",
        "__MACOSX",
        "__pycache__",
        "uv.lock",
    }
)


class InstallerError(RuntimeError):
    """Raised when the installer cannot continue safely."""


class UserAbort(InstallerError):
    """Raised when the user aborts during preflight or confirmation."""


class ConflictAction(Enum):
    """Available actions when a managed target path already exists."""

    OVERWRITE = "overwrite"
    MERGE = "merge"
    ABORT = "abort"


class PlanAction(Enum):
    """Concrete action for one payload root."""

    COPY = "copy"
    OVERWRITE = "overwrite"
    MERGE = "merge"


@dataclass(frozen=True, slots=True)
class SkippedEntry:
    """A source-relative entry left untouched during a merge."""

    relative_path: Path
    reason: str


@dataclass(frozen=True, slots=True)
class MergePlan:
    """Exact additions and skips for a non-destructive merge."""

    directories_to_create: tuple[Path, ...]
    files_to_copy: tuple[Path, ...]
    skipped_entries: tuple[SkippedEntry, ...]


@dataclass(frozen=True, slots=True)
class PlanItem:
    """Installation plan for one managed payload path."""

    relative_path: Path
    source_path: Path
    target_path: Path
    action: PlanAction
    merge_plan: MergePlan | None = None


@dataclass(frozen=True, slots=True)
class InstallPlan:
    """Complete preflight plan; applying it requires no further decisions."""

    source_root: Path
    target_root: Path
    items: tuple[PlanItem, ...]


@dataclass(slots=True)
class RollbackJournal:
    """Tracks changes required to restore the target after an I/O failure."""

    overwritten_backups: list[tuple[Path, Path]]
    created_roots: list[Path]
    created_files: list[Path]
    created_directories: list[Path]


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description=(
            "Apply the work-package orchestrator skeleton to an existing repository "
            "without touching paths outside the managed payload."
        )
    )
    parser.add_argument(
        "target",
        type=Path,
        help="Path to the existing target repository.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show the complete plan and exit without changing the target.",
    )
    parser.add_argument(
        "--on-conflict",
        choices=("ask", "merge", "overwrite", "abort"),
        default="ask",
        help=(
            "Conflict policy for all existing managed paths. The default asks "
            "per path. Merge never changes an existing file."
        ),
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Approve the final plan without the final confirmation prompt.",
    )
    parser.add_argument(
        "--allow-non-git",
        action="store_true",
        help="Allow a target without a .git file or directory.",
    )
    return parser.parse_args(argv)


def source_root_from_script(script_path: Path | None = None) -> Path:
    """Return the template root containing the managed payload."""
    resolved_script = (script_path or Path(__file__)).resolve()
    # <repo>/.tools/work-package-orchestrator/apply_to_repo.py
    return resolved_script.parents[2]


def path_lexists(path: Path) -> bool:
    """Return True for regular paths and broken symbolic links."""
    return os.path.lexists(path)


def is_ignored(path: Path) -> bool:
    """Return whether a source entry is a generated or platform-specific artifact."""
    return any(part in IGNORED_NAMES for part in path.parts) or path.suffix in {
        ".pyc",
        ".pyo",
    }


def validate_roots(source_root: Path, target_root: Path) -> None:
    """Validate source and target locations before prompting or writing."""
    if not source_root.is_dir():
        raise InstallerError(f"Template source root does not exist: {source_root}")
    if not target_root.is_dir():
        raise InstallerError(f"Target directory does not exist: {target_root}")

    source_resolved = source_root.resolve()
    target_resolved = target_root.resolve()
    if source_resolved == target_resolved:
        raise InstallerError(
            "Source and target repository are identical; nothing to apply."
        )
    if source_resolved in target_resolved.parents:
        raise InstallerError(
            "Target must not be nested inside the template source repository."
        )
    if target_resolved in source_resolved.parents:
        raise InstallerError(
            "Template source must not be nested inside the target repository."
        )

    missing = [path for path in PAYLOAD_PATHS if not path_lexists(source_root / path)]
    if missing:
        formatted = ", ".join(path.as_posix() for path in missing)
        raise InstallerError(f"Template payload is incomplete; missing: {formatted}")


def prompt_yes_no(
    prompt: str,
    *,
    input_fn: Callable[[str], str] = input,
    default: bool = False,
) -> bool:
    """Prompt for a yes/no answer."""
    suffix = " [Y/n] " if default else " [y/N] "
    while True:
        answer = input_fn(prompt + suffix).strip().lower()
        if not answer:
            return default
        if answer in {"y", "yes"}:
            return True
        if answer in {"n", "no"}:
            return False
        print("Please enter y or n.")


def prompt_conflict_action(
    relative_path: Path,
    *,
    input_fn: Callable[[str], str] = input,
) -> ConflictAction:
    """Ask how one existing managed path should be handled."""
    print(f"\nConflict: target path already exists: {relative_path.as_posix()}")
    print(
        "  [O] Overwrite — delete this existing file/directory completely and "
        "replace "
        "it with the skeleton version."
    )
    print(
        "  [M] Merge — copy only source paths that do not yet exist. Existing files "
        "and symlinks remain untouched; existing directories are retained and may "
        "receive "
        "missing descendants. File contents are never combined. An exact ADD/KEEP dry "
        "run is shown before anything is changed."
    )
    print("  [A] Abort — stop the complete installation before any change is made.")

    mapping = {
        "o": ConflictAction.OVERWRITE,
        "overwrite": ConflictAction.OVERWRITE,
        "m": ConflictAction.MERGE,
        "merge": ConflictAction.MERGE,
        "a": ConflictAction.ABORT,
        "abort": ConflictAction.ABORT,
    }
    while True:
        answer = input_fn("Choose Overwrite, Merge, or Abort [O/M/A]: ").strip().lower()
        action = mapping.get(answer)
        if action is not None:
            return action
        print("Please enter O, M, or A.")


def resolve_conflict_actions(
    source_root: Path,
    target_root: Path,
    *,
    policy: str,
    input_fn: Callable[[str], str] = input,
) -> dict[Path, ConflictAction]:
    """Collect every conflict decision before any target path is changed."""
    decisions: dict[Path, ConflictAction] = {}
    fixed_action = None if policy == "ask" else ConflictAction(policy)

    for relative_path in PAYLOAD_PATHS:
        source_path = source_root / relative_path
        target_path = target_root / relative_path
        if not path_lexists(source_path):
            raise InstallerError(f"Missing payload path: {source_path}")
        if not path_lexists(target_path):
            continue

        action = fixed_action or prompt_conflict_action(
            relative_path,
            input_fn=input_fn,
        )
        if action is ConflictAction.ABORT:
            raise UserAbort(
                "Aborted at conflict "
                f"{relative_path.as_posix()}; no files were changed."
            )
        decisions[relative_path] = action

    return decisions


def build_merge_plan(source_path: Path, target_path: Path) -> MergePlan:
    """Build an exact non-destructive merge plan for one payload root."""
    directories: set[Path] = set()
    files: set[Path] = set()
    skipped: list[SkippedEntry] = []

    def visit(source_entry: Path, relative_entry: Path) -> None:
        if is_ignored(relative_entry):
            return

        target_entry = target_path / relative_entry
        target_exists = path_lexists(target_entry)

        if source_entry.is_symlink() or source_entry.is_file():
            if target_exists:
                skipped.append(
                    SkippedEntry(relative_entry, "target entry already exists")
                )
            else:
                files.add(relative_entry)
            return

        if not source_entry.is_dir():
            return

        if target_exists:
            if target_entry.is_symlink() or not target_entry.is_dir():
                skipped.append(
                    SkippedEntry(
                        relative_entry,
                        "target entry blocks this source directory; subtree stays "
                        "untouched",
                    )
                )
                return
            if relative_entry != Path("."):
                skipped.append(
                    SkippedEntry(relative_entry, "target directory already exists")
                )
        elif relative_entry != Path("."):
            directories.add(relative_entry)

        for child in sorted(source_entry.iterdir(), key=lambda item: item.name):
            visit(child, relative_entry / child.name)

    if source_path.is_dir() and not source_path.is_symlink():
        if path_lexists(target_path) and (
            target_path.is_symlink() or not target_path.is_dir()
        ):
            skipped.append(
                SkippedEntry(
                    Path("."),
                    "target root blocks the source directory; entire subtree stays "
                    "untouched",
                )
            )
        else:
            for child in sorted(source_path.iterdir(), key=lambda item: item.name):
                visit(child, Path(child.name))
    else:
        if path_lexists(target_path):
            skipped.append(SkippedEntry(Path("."), "target file already exists"))
        else:
            files.add(Path("."))

    return MergePlan(
        directories_to_create=tuple(
            sorted(directories, key=lambda item: (len(item.parts), item.as_posix()))
        ),
        files_to_copy=tuple(sorted(files, key=lambda item: item.as_posix())),
        skipped_entries=tuple(
            sorted(skipped, key=lambda item: item.relative_path.as_posix())
        ),
    )


def ensure_safe_target_ancestors(target_root: Path, target_path: Path) -> None:
    """Reject parent symlinks or files that could redirect writes outside target."""
    try:
        relative = target_path.relative_to(target_root)
    except ValueError as error:
        raise InstallerError(
            f"Managed target path escapes the repository: {target_path}"
        ) from error

    current = target_root
    for part in relative.parts[:-1]:
        current = current / part
        if current.is_symlink():
            raise InstallerError(f"Managed path has a symlinked parent: {current}")
        if path_lexists(current) and not current.is_dir():
            raise InstallerError(f"Managed path has a non-directory parent: {current}")


def create_install_plan(
    source_root: Path,
    target_root: Path,
    decisions: dict[Path, ConflictAction],
) -> InstallPlan:
    """Create a complete immutable plan from preflight decisions."""
    items: list[PlanItem] = []
    for relative_path in PAYLOAD_PATHS:
        source_path = source_root / relative_path
        target_path = target_root / relative_path
        ensure_safe_target_ancestors(target_root, target_path)
        if not path_lexists(target_path):
            items.append(
                PlanItem(
                    relative_path=relative_path,
                    source_path=source_path,
                    target_path=target_path,
                    action=PlanAction.COPY,
                )
            )
            continue

        decision = decisions.get(relative_path)
        if decision is None:
            raise InstallerError(
                f"No conflict decision recorded for {relative_path.as_posix()}"
            )
        if decision is ConflictAction.OVERWRITE:
            items.append(
                PlanItem(
                    relative_path=relative_path,
                    source_path=source_path,
                    target_path=target_path,
                    action=PlanAction.OVERWRITE,
                )
            )
        elif decision is ConflictAction.MERGE:
            items.append(
                PlanItem(
                    relative_path=relative_path,
                    source_path=source_path,
                    target_path=target_path,
                    action=PlanAction.MERGE,
                    merge_plan=build_merge_plan(source_path, target_path),
                )
            )
        else:
            raise InstallerError("Abort decisions must be handled before planning.")

    return InstallPlan(
        source_root=source_root,
        target_root=target_root,
        items=tuple(items),
    )


def count_source_files(source_path: Path) -> int:
    """Count copyable files without traversing ignored runtime directories."""
    if source_path.is_file() or source_path.is_symlink():
        return 1

    count = 0
    for directory, names, files in os.walk(source_path, followlinks=False):
        relative_directory = Path(directory).relative_to(source_path)
        names[:] = [
            name
            for name in names
            if not is_ignored(relative_directory / name)
        ]
        count += sum(
            1
            for name in files
            if not is_ignored(relative_directory / name)
        )
    return count


def format_target_relative(target_root: Path, path: Path) -> str:
    """Format a path relative to the target repository."""
    return path.relative_to(target_root).as_posix()


def print_install_plan(plan: InstallPlan) -> None:
    """Print the full pre-application plan, including exact merge additions/skips."""
    print("\nInstallation dry run")
    print(f"Source: {plan.source_root}")
    print(f"Target: {plan.target_root}")

    for item in plan.items:
        relative = item.relative_path.as_posix()
        if item.action is PlanAction.COPY:
            print(
                f"\n[COPY] {relative} — target is absent; add complete payload "
                f"({count_source_files(item.source_path)} file(s))."
            )
        elif item.action is PlanAction.OVERWRITE:
            print(
                f"\n[OVERWRITE] {relative} — delete the existing target path "
                "completely "
                "and replace it with the skeleton version."
            )
        else:
            merge_plan = item.merge_plan
            if merge_plan is None:
                raise InstallerError(f"Missing merge plan for {relative}")
            print(f"\n[MERGE] {relative}")
            if not merge_plan.directories_to_create and not merge_plan.files_to_copy:
                print("  ADD: nothing")
            for directory in merge_plan.directories_to_create:
                target = item.target_path / directory
                print(f"  ADD DIR   {format_target_relative(plan.target_root, target)}")
            for source_file in merge_plan.files_to_copy:
                target = (
                    item.target_path
                    if source_file == Path(".")
                    else item.target_path / source_file
                )
                print(f"  ADD FILE  {format_target_relative(plan.target_root, target)}")
            if not merge_plan.skipped_entries:
                print("  KEEP: nothing")
            for skipped in merge_plan.skipped_entries:
                target = (
                    item.target_path
                    if skipped.relative_path == Path(".")
                    else item.target_path / skipped.relative_path
                )
                print(
                    f"  KEEP      {format_target_relative(plan.target_root, target)} "
                    f"— {skipped.reason}"
                )

    print(
        "\nOnly missing parent directories needed to host these managed paths may "
        "also be created; they are never overwritten or deleted as payload roots."
    )
    print("No other path is managed by this installer.")


def remove_path(path: Path) -> None:
    """Remove a file, directory, or symbolic link if it exists."""
    if not path_lexists(path):
        return
    if path.is_symlink() or path.is_file():
        path.unlink()
    else:
        shutil.rmtree(path)


def copy_ignore(_directory: str, names: list[str]) -> set[str]:
    """Return generated names that must never be propagated to another repository."""
    return {
        name
        for name in names
        if name in IGNORED_NAMES or name.endswith((".pyc", ".pyo"))
    }


def copy_path(
    source: Path,
    target: Path,
    *,
    ignore_generated: bool = True,
) -> None:
    """Copy one path while preserving metadata and optional generated artifacts."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.is_symlink():
        target.symlink_to(os.readlink(source), target_is_directory=source.is_dir())
    elif source.is_dir():
        shutil.copytree(
            source,
            target,
            symlinks=True,
            ignore=copy_ignore if ignore_generated else None,
        )
    else:
        shutil.copy2(source, target)


def create_missing_parent_directories(
    target_root: Path,
    parent: Path,
    journal: RollbackJournal,
) -> None:
    """Create missing managed-path parents and journal only new directories."""
    missing: list[Path] = []
    current = parent
    while current != target_root and not path_lexists(current):
        missing.append(current)
        current = current.parent
    if current != target_root and (current.is_symlink() or not current.is_dir()):
        raise InstallerError(f"Cannot create managed path below: {current}")

    for directory in reversed(missing):
        try:
            directory.mkdir(parents=False, exist_ok=False)
        except FileExistsError as error:
            raise InstallerError(
                "Target changed after the dry run; refusing to reuse parent: "
                f"{directory}"
            ) from error
        journal.created_directories.append(directory)


def copy_path_exclusive(source: Path, target: Path) -> None:
    """Copy a new path without ever replacing an entry created after preflight."""
    if target.parent.is_symlink() or not target.parent.is_dir():
        raise InstallerError(f"Target parent is not a safe directory: {target.parent}")
    if source.is_symlink():
        try:
            target.symlink_to(
                os.readlink(source),
                target_is_directory=source.is_dir(),
            )
        except FileExistsError as error:
            raise InstallerError(
                "Target changed after the dry run; refusing to overwrite: "
                f"{target}"
            ) from error
        return

    if source.is_file():
        created = False
        try:
            with source.open("rb") as source_handle:
                with target.open("xb") as target_handle:
                    created = True
                    shutil.copyfileobj(source_handle, target_handle)
            shutil.copystat(source, target, follow_symlinks=False)
        except FileExistsError as error:
            raise InstallerError(
                "Target changed after the dry run; refusing to overwrite: "
                f"{target}"
            ) from error
        except Exception:
            if created:
                with suppress(OSError):
                    remove_path(target)
            raise
        return

    if not source.is_dir():
        raise InstallerError(f"Unsupported source path type: {source}")

    try:
        target.mkdir(parents=False, exist_ok=False)
    except FileExistsError as error:
        raise InstallerError(
            "Target changed after the dry run; refusing to overwrite: "
            f"{target}"
        ) from error

    try:
        for child in sorted(source.iterdir(), key=lambda item: item.name):
            relative_child = child.relative_to(source)
            if is_ignored(relative_child):
                continue
            copy_path_exclusive(child, target / child.name)
        shutil.copystat(source, target, follow_symlinks=False)
    except Exception:
        with suppress(OSError):
            remove_path(target)
        raise


def rollback(journal: RollbackJournal) -> None:
    """Best-effort restoration after a failed installation."""
    for path in reversed(journal.created_files):
        with suppress(OSError):
            remove_path(path)
    for path in reversed(journal.created_roots):
        with suppress(OSError):
            remove_path(path)
    for path in reversed(journal.created_directories):
        with suppress(OSError):
            if path.is_dir() and not any(path.iterdir()):
                path.rmdir()
    for destination, backup in reversed(journal.overwritten_backups):
        with suppress(OSError):
            remove_path(destination)
            copy_path(backup, destination, ignore_generated=False)


def validate_plan_still_current(plan: InstallPlan) -> None:
    """Recheck all dry-run assumptions before the first target write."""
    for item in plan.items:
        ensure_safe_target_ancestors(plan.target_root, item.target_path)
        target_exists = path_lexists(item.target_path)
        if item.action is PlanAction.COPY:
            if target_exists:
                raise InstallerError(
                    "Copy target changed after the dry run; refusing to overwrite: "
                    f"{item.target_path}"
                )
            continue
        if item.action is PlanAction.OVERWRITE:
            if not target_exists:
                raise InstallerError(
                    "Overwrite target disappeared after the dry run; refusing to "
                    f"continue: {item.target_path}"
                )
            continue

        current_merge_plan = build_merge_plan(item.source_path, item.target_path)
        if current_merge_plan != item.merge_plan:
            raise InstallerError(
                "Merge target changed after the dry run; review a new plan for: "
                f"{item.target_path}"
            )


def apply_install_plan(plan: InstallPlan) -> None:
    """Apply a confirmed plan with best-effort rollback on failure."""
    validate_plan_still_current(plan)
    with tempfile.TemporaryDirectory(prefix="wp-orchestrator-backup-") as temp_dir:
        backup_root = Path(temp_dir)
        journal = RollbackJournal([], [], [], [])
        try:
            for index, item in enumerate(plan.items):
                ensure_safe_target_ancestors(plan.target_root, item.target_path)
                create_missing_parent_directories(
                    plan.target_root,
                    item.target_path.parent,
                    journal,
                )
                if item.action is PlanAction.COPY:
                    copy_path_exclusive(item.source_path, item.target_path)
                    journal.created_roots.append(item.target_path)
                    continue

                if item.action is PlanAction.OVERWRITE:
                    backup_path = backup_root / f"item-{index}"
                    copy_path(
                        item.target_path,
                        backup_path,
                        ignore_generated=False,
                    )
                    journal.overwritten_backups.append((item.target_path, backup_path))
                    remove_path(item.target_path)
                    copy_path(item.source_path, item.target_path)
                    continue

                merge_plan = item.merge_plan
                if merge_plan is None:
                    raise InstallerError(
                        f"Missing merge plan for {item.relative_path.as_posix()}"
                    )
                for relative_directory in merge_plan.directories_to_create:
                    target_directory = item.target_path / relative_directory
                    if path_lexists(target_directory):
                        raise InstallerError(
                            "Merge target changed after the dry run; refusing to "
                            f"replace or reuse: {target_directory}"
                        )
                    try:
                        target_directory.mkdir(parents=False, exist_ok=False)
                    except FileExistsError as error:
                        raise InstallerError(
                            "Merge target changed after the dry run; refusing to "
                            f"replace or reuse: {target_directory}"
                        ) from error
                    journal.created_directories.append(target_directory)
                for relative_file in merge_plan.files_to_copy:
                    source_file = (
                        item.source_path
                        if relative_file == Path(".")
                        else item.source_path / relative_file
                    )
                    target_file = (
                        item.target_path
                        if relative_file == Path(".")
                        else item.target_path / relative_file
                    )
                    copy_path_exclusive(source_file, target_file)
                    journal.created_files.append(target_file)
        except Exception:
            rollback(journal)
            raise


def ensure_git_target(
    target_root: Path,
    *,
    allow_non_git: bool,
    yes: bool,
    input_fn: Callable[[str], str] = input,
) -> None:
    """Guard against accidentally targeting an arbitrary directory."""
    if path_lexists(target_root / ".git") or allow_non_git:
        return
    warning = (
        f"Target {target_root} does not contain .git and does not look like a Git "
        "repository."
    )
    if yes:
        raise InstallerError(
            f"{warning} Re-run with --allow-non-git to approve this explicitly."
        )
    print(f"WARNING: {warning}")
    if not prompt_yes_no("Continue anyway?", input_fn=input_fn):
        raise UserAbort("Aborted before preflight; no files were changed.")


def main(
    argv: Sequence[str] | None = None,
    *,
    input_fn: Callable[[str], str] = input,
) -> int:
    """Run the overlay installer."""
    args = parse_args(argv)
    source_root = source_root_from_script()
    target_root = args.target.expanduser().resolve()

    try:
        validate_roots(source_root, target_root)
        ensure_git_target(
            target_root,
            allow_non_git=args.allow_non_git,
            yes=args.yes,
            input_fn=input_fn,
        )
        decisions = resolve_conflict_actions(
            source_root,
            target_root,
            policy=args.on_conflict,
            input_fn=input_fn,
        )
        plan = create_install_plan(source_root, target_root, decisions)
        print_install_plan(plan)

        if args.dry_run:
            print("\nDry run complete. No files were changed.")
            return 0

        if not args.yes and not prompt_yes_no(
            "\nApply exactly this plan?",
            input_fn=input_fn,
        ):
            raise UserAbort("Final confirmation declined; no files were changed.")

        apply_install_plan(plan)
        print("\nOrchestrator skeleton applied successfully.")
        print(
            "Next: open .tools/work-package-orchestrator/README.md in the target "
            "repository."
        )
        return 0
    except UserAbort as error:
        print(f"ABORTED: {error}", file=sys.stderr)
        return 2
    except (InstallerError, OSError, shutil.Error) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
