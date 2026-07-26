#!/usr/bin/env python3
"""Run repository work packages with one fresh Cursor CLI process per package."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, cast

import yaml


TOOL_ROOT = Path(__file__).resolve().parent
REPO_ROOT = TOOL_ROOT.parent.parent
DEFAULT_MANIFEST = REPO_ROOT / "docs/work-packages/manifest.yaml"
DEFAULT_CONFIG = TOOL_ROOT / "config/orchestrator.json"
STATE_PATH = REPO_ROOT / ".agent-state/status.json"
REPORTS_DIR = REPO_ROOT / ".agent-state/reports"
WORK_PACKAGE_ID_PATTERN = re.compile(r"^WP-\d{3,}$")
METADATA_PATTERN = re.compile(
    r"^## Metadata\s*```ya?ml\s*(?P<yaml>.*?)\s*```",
    flags=re.IGNORECASE | re.MULTILINE | re.DOTALL,
)
REQUIRED_REPORT_FIELDS = {
    "work_package",
    "status",
    "summary",
    "files_changed",
    "interfaces_added_or_changed",
    "verification",
    "architecture_decisions",
    "deviations",
    "remaining_issues",
}


class OrchestratorError(RuntimeError):
    """Raised when orchestration cannot safely continue."""


@dataclass(frozen=True, slots=True)
class WorkPackage:
    """A single manifest work package."""

    identifier: str
    title: str
    file: Path
    depends_on: tuple[str, ...]
    enabled: bool
    verification_commands: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class OrchestratorConfig:
    """Runtime configuration for Cursor CLI and deterministic verification."""

    cursor_command: tuple[str, ...]
    prompt_via_stdin: bool
    timeout_seconds: int
    verification_timeout_seconds: int
    require_completion_report: bool
    require_reported_verification: bool
    stop_on_failure: bool
    environment: dict[str, str]
    prompt_template: Path
    verification_shell: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class VerificationResult:
    """Result of one independently executed verification command."""

    command: str
    status: str
    returncode: int | None
    duration_seconds: float
    stdout: str
    stderr: str
    error: str | None = None


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Run work packages with one fresh Cursor CLI process per package."
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help=(
            "Actually invoke Cursor CLI; without this flag the command is a prompt "
            "dry run."
        ),
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help=(
            "Validate configuration and work-package contracts without printing "
            "prompts."
        ),
    )
    parser.add_argument("--only", help="Run or display only this work package ID.")
    parser.add_argument(
        "--from",
        dest="from_id",
        help="Start at this work package ID in manifest order.",
    )
    parser.add_argument(
        "--rerun-completed",
        action="store_true",
        help="Include packages already marked completed.",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST,
        help=(
            "Path to the manifest YAML; relative paths resolve from the current "
            "shell."
        ),
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG,
        help="Path to the orchestrator JSON config.",
    )
    return parser.parse_args(argv)


def load_yaml(path: Path) -> dict[str, Any]:
    """Load a YAML mapping."""
    if not path.is_file():
        raise OrchestratorError(f"Missing YAML file: {path}")
    content: object = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(content, dict):
        raise OrchestratorError(f"Expected YAML mapping in {path}")
    return cast(dict[str, Any], content)


def load_json(path: Path) -> dict[str, Any]:
    """Load a JSON mapping."""
    if not path.is_file():
        raise OrchestratorError(f"Missing JSON file: {path}")
    content: object = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(content, dict):
        raise OrchestratorError(f"Expected JSON object in {path}")
    return cast(dict[str, Any], content)


def require_positive_integer(data: dict[str, Any], key: str, default: int) -> int:
    """Read a positive integer configuration value."""
    value = data.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise OrchestratorError(f"config.{key} must be a positive integer.")
    return value


def require_boolean(data: dict[str, Any], key: str, default: bool) -> bool:
    """Read a strict boolean configuration value."""
    value = data.get(key, default)
    if not isinstance(value, bool):
        raise OrchestratorError(f"config.{key} must be a boolean.")
    return value


def require_string_sequence(
    data: dict[str, Any],
    key: str,
    default: list[str] | None = None,
) -> tuple[str, ...]:
    """Read a non-empty list of non-empty strings."""
    value = data.get(key, default)
    if not isinstance(value, list) or not value or not all(
        isinstance(item, str) and item for item in value
    ):
        raise OrchestratorError(f"config.{key} must be a non-empty string list.")
    return tuple(cast(list[str], value))


def resolve_tool_path(raw_path: str) -> Path:
    """Resolve an orchestrator-owned path inside the namespaced tool root."""
    candidate = Path(raw_path)
    if candidate.is_absolute():
        raise OrchestratorError("config.prompt_template must be tool-relative.")
    resolved = (TOOL_ROOT / candidate).resolve()
    if not resolved.is_relative_to(TOOL_ROOT):
        raise OrchestratorError("config.prompt_template escapes the tool namespace.")
    return resolved


def load_config(path: Path) -> OrchestratorConfig:
    """Load and validate the orchestrator configuration."""
    data = load_json(path)
    command = require_string_sequence(data, "cursor_command")

    prompt_template_raw = data.get("prompt_template", "config/work-package-prompt.md")
    if not isinstance(prompt_template_raw, str) or not prompt_template_raw:
        raise OrchestratorError("config.prompt_template must be a non-empty string.")
    prompt_template = resolve_tool_path(prompt_template_raw)
    if not prompt_template.is_file():
        raise OrchestratorError(f"Missing prompt template: {prompt_template}")

    raw_environment = data.get("environment", {})
    if not isinstance(raw_environment, dict) or not all(
        isinstance(key, str) and isinstance(value, str)
        for key, value in raw_environment.items()
    ):
        raise OrchestratorError("config.environment must be a string-to-string object.")
    environment = cast(dict[str, str], raw_environment)
    shell = require_string_sequence(
        data,
        "verification_shell",
        ["bash", "-lc"],
    )

    require_completion_report = require_boolean(
        data,
        "require_completion_report",
        True,
    )
    require_reported_verification = require_boolean(
        data,
        "require_reported_verification",
        True,
    )
    if require_reported_verification and not require_completion_report:
        raise OrchestratorError(
            "config.require_reported_verification requires a completion report."
        )

    return OrchestratorConfig(
        cursor_command=command,
        prompt_via_stdin=require_boolean(data, "prompt_via_stdin", False),
        timeout_seconds=require_positive_integer(data, "timeout_seconds", 7200),
        verification_timeout_seconds=require_positive_integer(
            data,
            "verification_timeout_seconds",
            1800,
        ),
        require_completion_report=require_completion_report,
        require_reported_verification=require_reported_verification,
        stop_on_failure=require_boolean(data, "stop_on_failure", True),
        environment=environment,
        prompt_template=prompt_template,
        verification_shell=shell,
    )


def parse_markdown_metadata(path: Path) -> dict[str, Any]:
    """Read the YAML block directly below a work package's Metadata heading."""
    text = path.read_text(encoding="utf-8")
    match = METADATA_PATTERN.search(text)
    if match is None:
        raise OrchestratorError(f"Missing '## Metadata' YAML block in {path}")
    metadata: object = yaml.safe_load(match.group("yaml"))
    if not isinstance(metadata, dict):
        raise OrchestratorError(f"Metadata block must be a YAML mapping in {path}")
    return cast(dict[str, Any], metadata)


def validate_markdown_contract(package: WorkPackage) -> None:
    """Ensure Markdown identity, dependencies, and commands match the manifest."""
    metadata = parse_markdown_metadata(package.file)
    if str(metadata.get("id", "")).strip() != package.identifier:
        raise OrchestratorError(
            f"{package.identifier} metadata id does not match its manifest entry."
        )
    if metadata.get("title") != package.title:
        raise OrchestratorError(
            f"{package.identifier} metadata title does not match its manifest entry."
        )

    raw_dependencies = metadata.get("depends_on", [])
    if not isinstance(raw_dependencies, list) or not all(
        isinstance(item, str) and WORK_PACKAGE_ID_PATTERN.fullmatch(item)
        for item in raw_dependencies
    ):
        raise OrchestratorError(
            f"{package.identifier} metadata depends_on must contain valid WP IDs."
        )
    metadata_dependencies = tuple(cast(list[str], raw_dependencies))
    if metadata_dependencies != package.depends_on:
        raise OrchestratorError(
            f"{package.identifier} dependency mismatch between manifest and Markdown: "
            f"{package.depends_on!r} != {metadata_dependencies!r}"
        )

    markdown = package.file.read_text(encoding="utf-8")
    missing_commands = [
        command for command in package.verification_commands if command not in markdown
    ]
    if missing_commands:
        raise OrchestratorError(
            f"{package.identifier} Markdown omits manifest verification command(s): "
            f"{missing_commands}"
        )

    report_path = f".agent-state/reports/{package.identifier}.json"
    if report_path not in markdown:
        raise OrchestratorError(
            f"{package.identifier} Markdown must require completion report "
            f"{report_path}"
        )


def load_work_packages(path: Path) -> list[WorkPackage]:
    """Load packages and validate identifiers, files, dependencies, and Markdown."""
    data = load_yaml(path)
    if data.get("version") != 1:
        raise OrchestratorError("manifest.version must be 1.")
    raw_packages = data.get("work_packages")
    if not isinstance(raw_packages, list) or not raw_packages:
        raise OrchestratorError("manifest.work_packages must be a non-empty list.")

    packages: list[WorkPackage] = []
    seen: set[str] = set()
    for raw_value in raw_packages:
        if not isinstance(raw_value, dict):
            raise OrchestratorError("Every work package entry must be a mapping.")
        raw = cast(dict[str, Any], raw_value)

        identifier = str(raw.get("id", "")).strip()
        if not WORK_PACKAGE_ID_PATTERN.fullmatch(identifier):
            raise OrchestratorError(
                f"Invalid work package id {identifier!r}; expected WP-NNN or "
                "higher width."
            )
        if identifier in seen:
            raise OrchestratorError(f"Duplicate work package id: {identifier}")

        raw_title = raw.get("title")
        if not isinstance(raw_title, str) or not raw_title.strip():
            raise OrchestratorError(f"{identifier}.title must be a non-empty string.")
        title = raw_title.strip()

        raw_file = raw.get("file")
        if not isinstance(raw_file, str) or not raw_file.strip():
            raise OrchestratorError(f"{identifier}.file must be a non-empty string.")
        relative_file = Path(raw_file)
        if relative_file.is_absolute() or not relative_file.is_relative_to(
            Path("docs/work-packages")
        ):
            raise OrchestratorError(
                f"{identifier}.file must be below docs/work-packages/."
            )
        package_file = (REPO_ROOT / relative_file).resolve()
        work_package_root = (REPO_ROOT / "docs/work-packages").resolve()
        if not package_file.is_relative_to(work_package_root):
            raise OrchestratorError(
                f"{identifier}.file escapes docs/work-packages/."
            )
        if not package_file.is_file():
            raise OrchestratorError(
                f"Work package {identifier} references missing file: {relative_file}"
            )

        raw_dependencies = raw.get("depends_on", [])
        if not isinstance(raw_dependencies, list) or not all(
            isinstance(item, str) and WORK_PACKAGE_ID_PATTERN.fullmatch(item)
            for item in raw_dependencies
        ):
            raise OrchestratorError(
                f"{identifier}.depends_on must contain only valid work-package IDs."
            )
        depends_on = tuple(cast(list[str], raw_dependencies))
        if len(set(depends_on)) != len(depends_on):
            raise OrchestratorError(f"{identifier}.depends_on contains duplicates.")
        unknown_or_forward = [item for item in depends_on if item not in seen]
        if unknown_or_forward:
            raise OrchestratorError(
                f"{identifier} has missing or later dependencies: {unknown_or_forward}"
            )

        commands = raw.get("verification_commands", [])
        if not isinstance(commands, list) or not commands or not all(
            isinstance(command, str) and command.strip() for command in commands
        ):
            raise OrchestratorError(
                f"{identifier}.verification_commands must be a non-empty string list."
            )
        command_values = cast(list[str], commands)
        if len(set(command_values)) != len(command_values):
            raise OrchestratorError(
                f"{identifier}.verification_commands contains duplicates."
            )
        raw_enabled = raw.get("enabled", True)
        if not isinstance(raw_enabled, bool):
            raise OrchestratorError(f"{identifier}.enabled must be a boolean.")

        package = WorkPackage(
            identifier=identifier,
            title=title,
            file=package_file,
            depends_on=depends_on,
            enabled=raw_enabled,
            verification_commands=tuple(command_values),
        )
        validate_markdown_contract(package)
        packages.append(package)
        seen.add(identifier)

    return packages


def load_state() -> dict[str, Any]:
    """Load persisted orchestration state."""
    if not STATE_PATH.exists():
        return {"version": 1, "work_packages": {}}
    state = load_json(STATE_PATH)
    if state.get("version", 1) != 1:
        raise OrchestratorError("State version must be 1.")
    state.setdefault("version", 1)
    packages = state.setdefault("work_packages", {})
    if not isinstance(packages, dict):
        raise OrchestratorError("State work_packages must be an object.")
    return state


def save_state(state: dict[str, Any]) -> None:
    """Persist orchestration state atomically."""
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = STATE_PATH.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(state, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(STATE_PATH)


def is_completed(identifier: str, state: dict[str, Any]) -> bool:
    """Return whether a work package is marked completed."""
    raw_packages = state.get("work_packages", {})
    if not isinstance(raw_packages, dict):
        return False
    package_state = raw_packages.get(identifier, {})
    return (
        isinstance(package_state, dict)
        and package_state.get("status") == "completed"
    )


def update_state(
    state: dict[str, Any],
    identifier: str,
    status: str,
    **details: Any,
) -> None:
    """Update and atomically persist one package status."""
    packages = state.setdefault("work_packages", {})
    if not isinstance(packages, dict):
        raise OrchestratorError("State work_packages must be an object.")
    packages[identifier] = {"status": status, **details}
    save_state(state)


def build_prompt(package: WorkPackage, config: OrchestratorConfig) -> str:
    """Render the prompt for exactly one work package."""
    template = config.prompt_template.read_text(encoding="utf-8")
    commands = "\n".join(
        f"   - `{command}`" for command in package.verification_commands
    )
    if not commands:
        commands = "   - No commands declared; the work package must justify this."

    try:
        relative_file = package.file.relative_to(REPO_ROOT).as_posix()
    except ValueError as error:
        raise OrchestratorError(
            f"Work package is outside repository root: {package.file}"
        ) from error

    try:
        return template.format(
            work_package_file=relative_file,
            work_package_id=package.identifier,
            verification_commands=commands,
        )
    except KeyError as error:
        raise OrchestratorError(
            f"Unknown placeholder in prompt template: {error.args[0]}"
        ) from error


def select_packages(
    packages: list[WorkPackage],
    *,
    only: str | None,
    from_id: str | None,
) -> list[WorkPackage]:
    """Select a singular or contiguous package set."""
    if only and from_id:
        raise OrchestratorError("Use either --only or --from, not both.")
    identifiers = [package.identifier for package in packages]
    if only:
        if only not in identifiers:
            raise OrchestratorError(f"Unknown work package: {only}")
        return [packages[identifiers.index(only)]]
    if from_id:
        if from_id not in identifiers:
            raise OrchestratorError(f"Unknown work package: {from_id}")
        return packages[identifiers.index(from_id) :]
    return packages


def run_agent(
    prompt: str,
    config: OrchestratorConfig,
) -> subprocess.CompletedProcess[str]:
    """Invoke one fresh Cursor CLI process in the target repository root."""
    environment = os.environ.copy()
    environment.update(config.environment)
    if config.prompt_via_stdin:
        command = list(config.cursor_command)
        stdin = prompt
    else:
        command = [*config.cursor_command, prompt]
        stdin = None

    return subprocess.run(
        command,
        cwd=REPO_ROOT,
        env=environment,
        input=stdin,
        text=True,
        check=False,
        timeout=config.timeout_seconds,
    )


def validate_completion_report(
    package: WorkPackage,
    config: OrchestratorConfig,
) -> dict[str, Any]:
    """Validate the completion-report schema and reported verification results."""
    report_path = REPORTS_DIR / f"{package.identifier}.json"
    report = load_json(report_path)
    missing_fields = sorted(REQUIRED_REPORT_FIELDS.difference(report))
    if missing_fields:
        raise OrchestratorError(
            f"Completion report {report_path} is missing fields: {missing_fields}"
        )
    if report.get("work_package") != package.identifier:
        raise OrchestratorError(
            f"Completion report has wrong work_package: {report_path}"
        )
    if report.get("status") != "completed":
        raise OrchestratorError(
            f"Completion report does not declare completed status: {report_path}"
        )

    if not isinstance(report.get("summary"), str):
        raise OrchestratorError(
            f"Completion report summary must be a string: {report_path}"
        )
    for field in (
        "files_changed",
        "interfaces_added_or_changed",
        "architecture_decisions",
        "deviations",
        "remaining_issues",
    ):
        if not isinstance(report.get(field), list):
            raise OrchestratorError(
                f"Completion report {field} must be a list: {report_path}"
            )

    verification = report.get("verification")
    if not isinstance(verification, list):
        raise OrchestratorError(
            f"Completion report verification must be a list: {report_path}"
        )
    if config.require_reported_verification:
        reported: dict[str, str] = {}
        for entry in verification:
            if not isinstance(entry, dict):
                continue
            command = entry.get("command")
            status = entry.get("status")
            if isinstance(command, str) and isinstance(status, str):
                reported[command] = status.lower()
        missing_or_failed = [
            command
            for command in package.verification_commands
            if reported.get(command) != "passed"
        ]
        if missing_or_failed:
            raise OrchestratorError(
                f"Completion report does not mark all required commands passed for "
                f"{package.identifier}: {missing_or_failed}"
            )
    return report


def run_verification_command(
    command: str,
    config: OrchestratorConfig,
) -> VerificationResult:
    """Run one deterministic verification command independently of the agent."""
    started = time.monotonic()
    shell_command = [*config.verification_shell, command]
    try:
        environment = os.environ.copy()
        environment.update(config.environment)
        result = subprocess.run(
            shell_command,
            cwd=REPO_ROOT,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
            timeout=config.verification_timeout_seconds,
        )
        duration = time.monotonic() - started
        status = "passed" if result.returncode == 0 else "failed"
        return VerificationResult(
            command=command,
            status=status,
            returncode=result.returncode,
            duration_seconds=round(duration, 3),
            stdout=result.stdout,
            stderr=result.stderr,
        )
    except subprocess.TimeoutExpired as error:
        duration = time.monotonic() - started
        stdout = error.stdout if isinstance(error.stdout, str) else ""
        stderr = error.stderr if isinstance(error.stderr, str) else ""
        return VerificationResult(
            command=command,
            status="failed",
            returncode=None,
            duration_seconds=round(duration, 3),
            stdout=stdout,
            stderr=stderr,
            error=(
                "Verification timed out after "
                f"{config.verification_timeout_seconds} seconds."
            ),
        )
    except FileNotFoundError as error:
        duration = time.monotonic() - started
        return VerificationResult(
            command=command,
            status="failed",
            returncode=None,
            duration_seconds=round(duration, 3),
            stdout="",
            stderr="",
            error=f"Verification shell executable not found: {error.filename}",
        )
    except OSError as error:
        duration = time.monotonic() - started
        return VerificationResult(
            command=command,
            status="failed",
            returncode=None,
            duration_seconds=round(duration, 3),
            stdout="",
            stderr="",
            error=f"Verification command could not be started: {error}",
        )


def print_verification_result(result: VerificationResult) -> None:
    """Print one independently executed verification result."""
    print(
        f"VERIFY {result.status.upper()} ({result.duration_seconds:.3f}s): "
        f"{result.command}"
    )
    if result.stdout.strip():
        print("--- stdout ---")
        print(result.stdout.rstrip())
    if result.stderr.strip():
        print("--- stderr ---", file=sys.stderr)
        print(result.stderr.rstrip(), file=sys.stderr)
    if result.error:
        print(f"--- error ---\n{result.error}", file=sys.stderr)


def run_verifications(
    package: WorkPackage,
    config: OrchestratorConfig,
) -> list[VerificationResult]:
    """Run all manifest commands and stop after the first failure."""
    results: list[VerificationResult] = []
    for command in package.verification_commands:
        result = run_verification_command(command, config)
        results.append(result)
        print_verification_result(result)
        if result.status != "passed":
            break
    return results


def handle_package_failure(
    *,
    package: WorkPackage,
    state: dict[str, Any],
    config: OrchestratorConfig,
    reason: str,
    details: dict[str, Any] | None = None,
) -> None:
    """Persist a failed state and either raise or emit a warning."""
    update_state(
        state,
        package.identifier,
        "failed",
        reason=reason,
        **(details or {}),
    )
    message = f"{package.identifier} failed: {reason}"
    if config.stop_on_failure:
        raise OrchestratorError(message)
    print(f"WARNING: {message}", file=sys.stderr)


def execute_package(
    package: WorkPackage,
    prompt: str,
    config: OrchestratorConfig,
    state: dict[str, Any],
) -> bool:
    """Execute one Cursor run, validate its report, and rerun verification commands."""
    report_path = REPORTS_DIR / f"{package.identifier}.json"
    if os.path.lexists(report_path):
        if report_path.is_symlink() or not report_path.is_file():
            raise OrchestratorError(
                f"Completion report path is not a file: {report_path}"
            )
        report_path.unlink()

    update_state(state, package.identifier, "running")
    try:
        agent_result = run_agent(prompt, config)
    except subprocess.TimeoutExpired as error:
        handle_package_failure(
            package=package,
            state=state,
            config=config,
            reason=f"Cursor CLI timed out after {error.timeout} seconds.",
        )
        return False
    except FileNotFoundError as error:
        handle_package_failure(
            package=package,
            state=state,
            config=config,
            reason=(
                "Cursor CLI executable not found. Install it and verify "
                "`agent --version`."
            ),
            details={"executable": error.filename},
        )
        return False
    except OSError as error:
        handle_package_failure(
            package=package,
            state=state,
            config=config,
            reason=f"Cursor CLI could not be started: {error}",
        )
        return False

    if agent_result.returncode != 0:
        handle_package_failure(
            package=package,
            state=state,
            config=config,
            reason=f"Cursor CLI returned {agent_result.returncode}.",
            details={"returncode": agent_result.returncode},
        )
        return False

    if config.require_completion_report:
        try:
            validate_completion_report(package, config)
        except (OSError, json.JSONDecodeError, OrchestratorError) as error:
            handle_package_failure(
                package=package,
                state=state,
                config=config,
                reason=str(error),
            )
            return False

    verification_results = run_verifications(package, config)
    failed = [result for result in verification_results if result.status != "passed"]
    if failed:
        handle_package_failure(
            package=package,
            state=state,
            config=config,
            reason=f"Independent verification failed: {failed[0].command}",
            details={
                "verification": [asdict(result) for result in verification_results]
            },
        )
        return False

    update_state(
        state,
        package.identifier,
        "completed",
        verification=[asdict(result) for result in verification_results],
    )
    print(f"COMPLETED {package.identifier}")
    return True


def main(argv: Sequence[str] | None = None) -> int:
    """Run the work-package orchestrator."""
    args = parse_args(argv)
    try:
        config = load_config(args.config.expanduser().resolve())
        packages = load_work_packages(args.manifest.expanduser().resolve())
        selected = select_packages(packages, only=args.only, from_id=args.from_id)
        state = load_state()

        enabled_count = sum(package.enabled for package in packages)
        if args.validate_only:
            print(
                f"Validated {len(packages)} work package(s); {enabled_count} enabled."
            )
            print(f"Repository root: {REPO_ROOT}")
            print(f"Cursor command: {list(config.cursor_command)}")
            print(f"Verification shell: {list(config.verification_shell)}")
            print("Manifest and Markdown package contracts are consistent.")
            return 0

        any_selected = False
        for package in selected:
            if not package.enabled:
                print(f"SKIP {package.identifier}: disabled in manifest.")
                continue
            if is_completed(package.identifier, state) and not args.rerun_completed:
                print(f"SKIP {package.identifier}: already completed.")
                continue

            incomplete_dependencies = [
                dependency
                for dependency in package.depends_on
                if not is_completed(dependency, state)
            ]
            if incomplete_dependencies:
                message = (
                    f"{package.identifier} has incomplete dependencies: "
                    f"{incomplete_dependencies}"
                )
                if config.stop_on_failure:
                    raise OrchestratorError(message)
                print(f"SKIP {message}", file=sys.stderr)
                continue

            any_selected = True
            prompt = build_prompt(package, config)
            print(f"\n=== {package.identifier}: {package.title} ===")
            if not args.execute:
                print(prompt)
                continue

            execute_package(package, prompt, config, state)

        if not any_selected:
            print("No enabled, incomplete work packages selected.")
        elif not args.execute:
            print("\nDry-run only. Add --execute to invoke Cursor CLI.")
        return 0
    except (
        OSError,
        ValueError,
        yaml.YAMLError,
        json.JSONDecodeError,
        OrchestratorError,
    ) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
