#!/usr/bin/env python3
"""Validate and import project_orchestrator_bundle.zip or an unzipped directory.

The script is intentionally dependency-free. It accepts either
``project_orchestrator_bundle.zip`` or an already unzipped
``project_orchestrator_bundle/`` directory at repository root. It delegates ZIP
safety and transactional file application to the namespaced importer, then
validates the resulting work-package contracts with the already initialized
orchestrator environment before the transaction is committed. The input ZIP or
directory is deleted only after complete success.
"""

from __future__ import annotations

import argparse
import importlib.util
import shutil
import stat
import subprocess
import sys
import zipfile
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from types import ModuleType, TracebackType
from typing import Self

DEFAULT_BUNDLE_NAME = "project_orchestrator_bundle.zip"
DEFAULT_BUNDLE_DIR_NAME = "project_orchestrator_bundle"
VALIDATION_REPORT_NAME = "project_orchestrator_bundle.validation-errors.txt"
TOOL_RELATIVE_PATH = Path(".tools/work-package-orchestrator")
BUNDLE_IMPORTER_RELATIVE_PATH = TOOL_RELATIVE_PATH / "apply_project_bundle.py"
ORCHESTRATOR_RELATIVE_PATH = TOOL_RELATIVE_PATH / "run_work_packages.py"
CONTRACT_VALIDATION_TIMEOUT_SECONDS = 600
# Match repository .gitignore OS artifacts: .DS_Store and __MACOSX/
IGNORED_OS_ARTIFACT_FILENAMES = frozenset({".DS_Store"})
IGNORED_OS_ARTIFACT_DIRNAMES = frozenset({"__MACOSX"})


@dataclass(frozen=True, slots=True)
class ImportFailure:
    """One deterministic root-import failure and its repair guidance."""

    code: str
    message: str
    remediation: str
    repository_changed: bool = False
    second_pass_applicable: bool = True


class ImportWorkflowError(RuntimeError):
    """Raised when the root-level import workflow cannot finish safely."""

    def __init__(self, failure: ImportFailure) -> None:
        super().__init__(failure.message)
        self.failure = failure


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse root-level import arguments."""
    parser = argparse.ArgumentParser(
        description=(
            "Validate and import project_orchestrator_bundle.zip or an unzipped "
            f"{DEFAULT_BUNDLE_DIR_NAME}/ directory from the current repository. "
            "The input ZIP or directory is deleted only after a successful import."
        )
    )
    parser.add_argument(
        "--bundle",
        type=Path,
        help=(
            "Bundle ZIP or unzipped directory path. Relative paths resolve from "
            "repository root. Defaults to "
            f"{DEFAULT_BUNDLE_NAME} if present, otherwise "
            f"{DEFAULT_BUNDLE_DIR_NAME}/ in repository root."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "Run every structural validation and print the exact file plan without "
            "changing the repository or deleting the input ZIP or directory."
        ),
    )
    parser.add_argument(
        "--keep-zip",
        action="store_true",
        help="Keep the input ZIP or directory after a successful import.",
    )
    parser.add_argument(
        "--allow-non-git",
        action="store_true",
        help="Allow a repository root without a .git file or directory.",
    )
    return parser.parse_args(argv)


def repository_root_from_script(script_path: Path | None = None) -> Path:
    """Return the repository root containing this convenience entry point."""
    return (script_path or Path(__file__)).resolve().parent


def resolve_bundle_path(repo_root: Path, raw_bundle: Path | None) -> Path:
    """Resolve the requested bundle ZIP or directory without depending on cwd."""
    if raw_bundle is not None:
        candidate = raw_bundle
        if not candidate.is_absolute():
            candidate = repo_root / candidate
        return candidate.expanduser().resolve()

    zip_candidate = (repo_root / DEFAULT_BUNDLE_NAME).resolve()
    if zip_candidate.is_file():
        return zip_candidate
    dir_candidate = (repo_root / DEFAULT_BUNDLE_DIR_NAME).resolve()
    if dir_candidate.is_dir():
        return dir_candidate
    return zip_candidate


def other_root_zip_candidates(repo_root: Path, expected: Path) -> tuple[str, ...]:
    """List other root ZIPs that may simply have the wrong handoff filename."""
    candidates: list[str] = []
    root_zips = sorted(
        repo_root.glob("*.zip"),
        key=lambda item: item.name.lower(),
    )
    for candidate in root_zips:
        if candidate.is_file() and candidate.resolve() != expected:
            candidates.append(candidate.name)
    return tuple(candidates)


def other_root_bundle_dir_candidates(
    repo_root: Path,
    expected: Path,
) -> tuple[str, ...]:
    """List other root directories that look like a misnamed unzipped bundle."""
    candidates: list[str] = []
    expected_resolved = expected.resolve()
    for candidate in sorted(repo_root.iterdir(), key=lambda item: item.name.lower()):
        if not candidate.is_dir() or candidate.resolve() == expected_resolved:
            continue
        if (candidate / "_bundle_manifest.json").is_file():
            candidates.append(f"{candidate.name}/")
    return tuple(candidates)


def is_ignored_os_artifact(path: str) -> bool:
    """Return whether a bundle-relative path is a known OS artifact to skip."""
    relative = PurePosixPath(path.rstrip("/"))
    if not relative.parts:
        return False
    if relative.name in IGNORED_OS_ARTIFACT_FILENAMES:
        return True
    return any(part in IGNORED_OS_ARTIFACT_DIRNAMES for part in relative.parts)


class DirectoryBundleArchive:
    """Present an unzipped bundle directory through the ZipFile read surface."""

    def __init__(self, root: Path) -> None:
        if not root.is_dir():
            raise ValueError(f"Bundle directory does not exist: {root}")
        self.root = root
        self._infos = tuple(self._build_infos())

    def _build_infos(self) -> list[zipfile.ZipInfo]:
        infos: list[zipfile.ZipInfo] = []
        for path in sorted(self.root.rglob("*")):
            relative = path.relative_to(self.root).as_posix()
            if is_ignored_os_artifact(relative):
                continue
            if path.is_symlink():
                info = zipfile.ZipInfo(relative)
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
                info.file_size = 0
                infos.append(info)
                continue
            if path.is_dir():
                continue
            if not path.is_file():
                raise ValueError(
                    f"Unsupported non-file entry in bundle directory: {relative}"
                )
            info = zipfile.ZipInfo(relative)
            info.file_size = path.stat().st_size
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            infos.append(info)
        return infos

    def infolist(self) -> list[zipfile.ZipInfo]:
        """Return ZipInfo entries for every payload file under the directory."""
        return list(self._infos)

    def read(self, member: str | zipfile.ZipInfo) -> bytes:
        """Read one directory entry as raw bytes."""
        name = member.filename if isinstance(member, zipfile.ZipInfo) else member
        if is_ignored_os_artifact(name):
            raise KeyError(f"There is no item named {name!r} in the archive")
        relative = PurePosixPath(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError(f"Unsafe bundle path inside directory archive: {name}")
        path = self.root.joinpath(*relative.parts)
        if path.is_symlink():
            return path.read_bytes()
        if not path.is_file():
            raise KeyError(f"There is no item named {name!r} in the archive")
        return path.read_bytes()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        return None


class FilteredOsArtifactArchive:
    """Expose a ZipFile while omitting known OS artifact entries."""

    def __init__(self, archive: zipfile.ZipFile) -> None:
        self._archive = archive
        self._infos = tuple(
            info
            for info in archive.infolist()
            if not is_ignored_os_artifact(info.filename)
        )

    def infolist(self) -> list[zipfile.ZipInfo]:
        """Return ZipInfo entries excluding ignored OS artifacts."""
        return list(self._infos)

    def read(self, member: str | zipfile.ZipInfo) -> bytes:
        """Read one non-ignored ZIP entry as raw bytes."""
        name = member.filename if isinstance(member, zipfile.ZipInfo) else member
        if is_ignored_os_artifact(name):
            raise KeyError(f"There is no item named {name!r} in the archive")
        return self._archive.read(member)


@contextmanager
def open_bundle_archive(
    bundle_path: Path,
) -> Iterator[DirectoryBundleArchive | FilteredOsArtifactArchive]:
    """Open a bundle ZIP or unzipped directory for the shared engine APIs."""
    if bundle_path.is_dir():
        with DirectoryBundleArchive(bundle_path) as archive:
            yield archive
        return
    with zipfile.ZipFile(bundle_path) as archive:
        yield FilteredOsArtifactArchive(archive)


def describe_bundle_kind(bundle_path: Path) -> str:
    """Return a short operator-facing label for the bundle input kind."""
    return "directory" if bundle_path.is_dir() else "ZIP"


def load_bundle_engine(repo_root: Path) -> ModuleType:
    """Load the namespaced dependency-free bundle engine from this repository."""
    engine_path = repo_root / BUNDLE_IMPORTER_RELATIVE_PATH
    if not engine_path.is_file():
        raise ImportWorkflowError(
            ImportFailure(
                "IMPORT-SETUP-001",
                f"Missing bundle importer: {engine_path}",
                "Reapply or restore the complete orchestrator skeleton before "
                "importing a ChatGPT Pro bundle.",
                second_pass_applicable=False,
            )
        )
    spec = importlib.util.spec_from_file_location(
        "work_package_bundle_engine_runtime",
        engine_path,
    )
    if spec is None or spec.loader is None:
        raise ImportWorkflowError(
            ImportFailure(
                "IMPORT-SETUP-002",
                f"Cannot load bundle importer module from {engine_path}",
                "Restore the unmodified apply_project_bundle.py from the skeleton.",
                second_pass_applicable=False,
            )
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def orchestrator_python(repo_root: Path) -> Path:
    """Locate the initialized isolated Python environment for the orchestrator."""
    tool_root = repo_root / TOOL_RELATIVE_PATH
    candidates = (
        tool_root / ".venv/bin/python",
        tool_root / ".venv/Scripts/python.exe",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise ImportWorkflowError(
        ImportFailure(
            "IMPORT-ENV-001",
            "The namespaced orchestrator environment is not initialized; no .venv "
            "Python executable was found.",
            "From repository root run: uv sync --project "
            ".tools/work-package-orchestrator --python 3.12 --dev --locked",
            second_pass_applicable=False,
        )
    )


def validate_orchestrator_environment(repo_root: Path) -> None:
    """Verify that the initialized tool environment can load its runtime dependency."""
    python_executable = orchestrator_python(repo_root)
    orchestrator = repo_root / ORCHESTRATOR_RELATIVE_PATH
    if not orchestrator.is_file():
        raise ImportWorkflowError(
            ImportFailure(
                "IMPORT-SETUP-003",
                f"Missing orchestrator executable: {orchestrator}",
                "Restore the complete .tools/work-package-orchestrator namespace.",
                second_pass_applicable=False,
            )
        )
    command = [
        str(python_executable),
        "-c",
        "import yaml; print(yaml.__version__)",
    ]
    try:
        completed = subprocess.run(
            command,
            cwd=repo_root,
            text=True,
            capture_output=True,
            check=False,
            timeout=30,
        )
    except subprocess.TimeoutExpired as error:
        raise ImportWorkflowError(
            ImportFailure(
                "IMPORT-ENV-002",
                "The orchestrator environment dependency check exceeded 30 seconds.",
                "Recreate the isolated environment with: uv sync --project "
                ".tools/work-package-orchestrator --python 3.12 --dev --locked",
                second_pass_applicable=False,
            )
        ) from error
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip()
        raise ImportWorkflowError(
            ImportFailure(
                "IMPORT-ENV-003",
                "The initialized orchestrator Python cannot import PyYAML. "
                f"Interpreter: {python_executable}. Details: "
                f"{detail or 'no diagnostic output'}",
                "Delete .tools/work-package-orchestrator/.venv using your "
                "platform's normal file-removal command, then run: uv sync "
                "--project .tools/work-package-orchestrator --python 3.12 --dev "
                "--locked",
                second_pass_applicable=False,
            )
        )


def run_orchestrator_contract_validation(repo_root: Path) -> str:
    """Validate manifest, WP metadata, dependencies, commands, and prompt config."""
    python_executable = orchestrator_python(repo_root)
    orchestrator = repo_root / ORCHESTRATOR_RELATIVE_PATH
    if not orchestrator.is_file():
        raise ImportWorkflowError(
            ImportFailure(
                "IMPORT-SETUP-003",
                f"Missing orchestrator executable: {orchestrator}",
                "Restore the complete .tools/work-package-orchestrator namespace.",
                second_pass_applicable=False,
            )
        )
    command = [
        str(python_executable),
        str(orchestrator),
        "--validate-only",
    ]
    try:
        completed = subprocess.run(
            command,
            cwd=repo_root,
            text=True,
            capture_output=True,
            check=False,
            timeout=CONTRACT_VALIDATION_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as error:
        raise ImportWorkflowError(
            ImportFailure(
                "IMPORT-CONTRACT-001",
                "Orchestrator --validate-only exceeded "
                f"{CONTRACT_VALIDATION_TIMEOUT_SECONDS} seconds.",
                "Inspect the generated manifest and config for unexpectedly expensive "
                "or blocking validation behavior, then return a corrected bundle.",
            )
        ) from error
    output_parts = []
    if completed.stdout.strip():
        output_parts.append("STDOUT:\n" + completed.stdout.rstrip())
    if completed.stderr.strip():
        output_parts.append("STDERR:\n" + completed.stderr.rstrip())
    output = "\n\n".join(output_parts) or "No validator output was produced."
    if completed.returncode != 0:
        raise ImportWorkflowError(
            ImportFailure(
                "IMPORT-CONTRACT-002",
                "The generated planning layer failed the orchestrator's deterministic "
                f"--validate-only gate (exit code {completed.returncode}).\n{output}",
                "Correct the reported manifest/WP/config mismatch. Preserve the fixed "
                "bundle structure and return a replacement ZIP with the same filename.",
            )
        )
    return output


def validation_report_path(repo_root: Path) -> Path:
    """Return the deterministic repair-report path beside the expected ZIP."""
    return repo_root / VALIDATION_REPORT_NAME


def render_failure_report(
    *,
    repo_root: Path,
    bundle_path: Path,
    failure: ImportFailure,
) -> str:
    """Render an actionable report suitable for manual repair or a second LLM pass."""
    input_label = describe_bundle_kind(bundle_path)
    repository_status = (
        "Repository changes may have been retained; inspect git diff before retrying."
        if failure.repository_changed
        else (
            f"No bundle changes were retained. The input {input_label} was not deleted."
        )
    )
    lines = [
        "PROJECT ORCHESTRATOR BUNDLE IMPORT — FAILED",
        "=" * 47,
        f"Error code: {failure.code}",
        f"Repository: {repo_root}",
        f"Bundle: {bundle_path}",
        f"Repository status: {repository_status}",
        "",
        "Problem",
        "-------",
        failure.message,
        "",
        "Required correction",
        "-------------------",
        failure.remediation,
        "",
        "Second-pass handoff",
        "-------------------",
    ]
    if failure.second_pass_applicable:
        lines.extend(
            [
                (
                    "Give ChatGPT Pro the rejected project_orchestrator_bundle.zip, "
                    "this report, and the same repository/project_context inputs. "
                    "Instruct it to correct only the bundle contract violations and "
                    "return exactly one replacement ZIP named "
                    "project_orchestrator_bundle.zip. Do not implement application "
                    "code."
                ),
                "",
            ]
        )
    else:
        lines.extend(
            [
                (
                    "Not applicable. This is a local repository, environment, "
                    "invocation, or cleanup problem; changing the ChatGPT Pro bundle "
                    "will not fix it."
                ),
                "",
            ]
        )
    return "\n".join(lines)


def write_failure_report(
    *,
    repo_root: Path,
    bundle_path: Path,
    failure: ImportFailure,
) -> Path:
    """Persist and return the deterministic repair report."""
    report_path = validation_report_path(repo_root)
    report_path.write_text(
        render_failure_report(
            repo_root=repo_root,
            bundle_path=bundle_path,
            failure=failure,
        ),
        encoding="utf-8",
    )
    return report_path


def remove_stale_failure_report(repo_root: Path) -> None:
    """Remove a prior validation report after a clean validation or import."""
    report = validation_report_path(repo_root)
    try:
        report.unlink()
    except FileNotFoundError:
        pass
    except OSError as error:
        print(f"WARNING: Could not remove stale validation report: {error}")


def execute_import(
    *,
    repo_root: Path,
    bundle_path: Path,
    dry_run: bool,
    keep_zip: bool,
    allow_non_git: bool,
    engine: ModuleType,
    contract_validator: Callable[[Path], str],
    environment_validator: Callable[[Path], None] | None,
) -> None:
    """Validate and transactionally apply a complete project bundle."""
    bundle_is_dir = bundle_path.is_dir()
    bundle_is_file = bundle_path.is_file()
    if not bundle_is_dir and not bundle_is_file:
        zip_alternatives = other_root_zip_candidates(repo_root, bundle_path)
        dir_alternatives = other_root_bundle_dir_candidates(repo_root, bundle_path)
        notes: list[str] = []
        if zip_alternatives:
            notes.append(
                "Other ZIP file(s) found in repository root: "
                + ", ".join(zip_alternatives)
                + "."
            )
        if dir_alternatives:
            notes.append(
                "Other unzipped bundle directory candidate(s) found: "
                + ", ".join(dir_alternatives)
            )
        default_dir = repo_root / DEFAULT_BUNDLE_DIR_NAME
        if (
            not notes
            and default_dir.resolve() != bundle_path.resolve()
            and default_dir.is_dir()
        ):
            notes.append(
                f"Unzipped directory found at {DEFAULT_BUNDLE_DIR_NAME}/; pass "
                f"--bundle {DEFAULT_BUNDLE_DIR_NAME} or rename/move it as needed."
            )
        candidate_note = (" " + " ".join(notes)) if notes else ""
        raise ImportWorkflowError(
            ImportFailure(
                "IMPORT-BUNDLE-001",
                f"Bundle ZIP or directory does not exist: {bundle_path}."
                f"{candidate_note}",
                f"Place the ChatGPT Pro output in repository root as "
                f"{DEFAULT_BUNDLE_NAME} or unzip it to {DEFAULT_BUNDLE_DIR_NAME}/, "
                "rename the intended root ZIP/directory accordingly, or pass "
                "--bundle with its exact path.",
                second_pass_applicable=False,
            )
        )

    try:
        engine.ensure_git_target(repo_root, allow_non_git=allow_non_git)
    except engine.BundleError as error:
        raise ImportWorkflowError(
            ImportFailure(
                "IMPORT-SETUP-004",
                str(error),
                "Run the importer from an initialized Git repository, or use "
                "--allow-non-git only when that target is intentional.",
                second_pass_applicable=False,
            )
        ) from error

    input_kind = describe_bundle_kind(bundle_path)
    try:
        with open_bundle_archive(bundle_path) as archive:
            manifest = engine.load_bundle_manifest(archive)
            files = engine.validate_archive_entries(archive, manifest)
            engine.require_complete_bundle(
                archive,
                manifest,
                files,
                repo_root,
            )
            plan = engine.create_plan(bundle_path, repo_root, manifest)
            engine.print_plan(plan)
            if dry_run:
                print("\nComplete bundle validation succeeded.")
                print(
                    f"Dry run complete. No files were changed; {input_kind} retained."
                )
                return

            if environment_validator is not None:
                environment_validator(repo_root)

            validation_output: list[str] = []

            def post_apply_validation() -> None:
                validation_output.append(contract_validator(repo_root))

            engine.apply_plan(
                plan,
                archive,
                files,
                post_apply_validation=post_apply_validation,
            )
    except ImportWorkflowError:
        raise
    except (
        engine.BundleError,
        OSError,
        ValueError,
        KeyError,
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
    ) as error:
        changed = "rollback could not fully restore" in str(error).lower()
        raise ImportWorkflowError(
            ImportFailure(
                "IMPORT-BUNDLE-VALIDATION-001",
                str(error),
                "Correct the exact structural or content finding above. The bundle "
                "must follow the output contract in "
                ".tools/work-package-orchestrator/prompts/"
                "legacy_chatgpt-pro-create-work-packages.md.",
                repository_changed=changed,
            )
        ) from error

    delete_root_copy = not keep_zip and bundle_path.parent == repo_root
    if delete_root_copy:
        try:
            if bundle_is_dir:
                shutil.rmtree(bundle_path)
            else:
                bundle_path.unlink()
        except OSError as error:
            raise ImportWorkflowError(
                ImportFailure(
                    "IMPORT-CLEANUP-001",
                    "The project bundle was applied and validated, but the input "
                    f"{input_kind} could not be deleted: {error}",
                    f"Delete {bundle_path} manually. Do not rerun the import "
                    "unless the planning bundle itself must be applied again.",
                    repository_changed=True,
                    second_pass_applicable=False,
                )
            ) from error

    remove_stale_failure_report(repo_root)
    if validation_output:
        print("\nOrchestrator contract validation")
        print(validation_output[0])
    print("\nProject orchestrator bundle imported successfully.")
    if delete_root_copy:
        print(f"Input {input_kind} deleted: {bundle_path}")
    elif keep_zip:
        print(f"Input {input_kind} retained by request: {bundle_path}")
    else:
        print(
            f"Input {input_kind} retained because it is outside repository root: "
            f"{bundle_path}"
        )
    print("The orchestrator --validate-only gate passed inside the import transaction.")


def main(
    argv: Sequence[str] | None = None,
    *,
    repo_root: Path | None = None,
    engine: ModuleType | None = None,
    contract_validator: Callable[[Path], str] = run_orchestrator_contract_validation,
    environment_validator: Callable[[Path], None] | None = None,
) -> int:
    """Run the root-level one-command import workflow."""
    args = parse_args(argv)
    root = (repo_root or repository_root_from_script()).resolve()
    bundle_path = resolve_bundle_path(root, args.bundle)
    try:
        bundle_engine = engine or load_bundle_engine(root)
        effective_environment_validator = environment_validator
        if (
            effective_environment_validator is None
            and contract_validator is run_orchestrator_contract_validation
        ):
            effective_environment_validator = validate_orchestrator_environment
        execute_import(
            repo_root=root,
            bundle_path=bundle_path,
            dry_run=args.dry_run,
            keep_zip=args.keep_zip,
            allow_non_git=args.allow_non_git,
            engine=bundle_engine,
            contract_validator=contract_validator,
            environment_validator=effective_environment_validator,
        )
        return 0
    except ImportWorkflowError as error:
        try:
            report_path = write_failure_report(
                repo_root=root,
                bundle_path=bundle_path,
                failure=error.failure,
            )
        except OSError as report_error:
            print(
                f"ERROR [{error.failure.code}]: {error.failure.message}",
                file=sys.stderr,
            )
            print(
                f"Additionally failed to write validation report: {report_error}",
                file=sys.stderr,
            )
            return 1
        print(
            f"ERROR [{error.failure.code}]: {error.failure.message}",
            file=sys.stderr,
        )
        print(f"Repair report written to: {report_path}", file=sys.stderr)
        return 1
    except Exception as error:  # pragma: no cover - last-resort
        failure = ImportFailure(
            "IMPORT-UNEXPECTED-001",
            f"Unexpected importer failure: {type(error).__name__}: {error}",
            "Inspect the traceback with Python diagnostics, restore the skeleton "
            "script if modified, and retry. The input ZIP or directory has been "
            "retained.",
            second_pass_applicable=False,
        )
        try:
            report_path = write_failure_report(
                repo_root=root,
                bundle_path=bundle_path,
                failure=failure,
            )
            print(f"Repair report written to: {report_path}", file=sys.stderr)
        except OSError:
            pass
        print(f"ERROR [{failure.code}]: {failure.message}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
