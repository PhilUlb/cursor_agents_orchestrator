#!/usr/bin/env python3
"""Shared deterministic policy and quality harness for Cursor and Codex.

The module intentionally uses only the Python standard library, so hook execution
requires no application virtual environment. It supports Linux, macOS, and WSL only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, cast

TOOL_ROOT = Path(__file__).resolve().parent
REPO_ROOT = TOOL_ROOT.parents[1]
DEFAULT_CONFIG = TOOL_ROOT / "config/harness.json"
DEFAULT_STATE_DIR = REPO_ROOT / ".agent-state/harness"
SUPPORTED_PLATFORMS = frozenset({"cursor", "codex"})
SUPPORTED_EVENTS = frozenset(
    {"before-shell-execution", "pre-tool-use", "stop", "user-prompt-submit"}
)
READ_ONLY_GIT_SUBCOMMANDS = frozenset(
    {
        "blame",
        "cat-file",
        "count-objects",
        "describe",
        "diff",
        "for-each-ref",
        "grep",
        "help",
        "log",
        "ls-files",
        "ls-tree",
        "name-rev",
        "rev-parse",
        "shortlog",
        "show",
        "status",
        "version",
        "whatchanged",
    }
)
SHELL_WRAPPERS = frozenset({"bash", "dash", "sh", "zsh"})
EXECUTION_WRAPPERS = frozenset({"builtin", "command", "exec", "nohup", "sudo"})
SHELL_OPERATORS = frozenset({"&&", "||", ";", "|", "&", "(", ")"})
ASSIGNMENT_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$", flags=re.DOTALL)
BARE_GIT_PATTERN = re.compile(r"(?<![A-Za-z0-9_.-])git(?![A-Za-z0-9_.-])")
GIT_METADATA_PATTERN = re.compile(r"(?:^|[\s'\"=:;/])\.git(?:$|[\s'\"/\\;])")
GIT_AUTHORIZATION_MARKER = re.compile(
    r"\[git:(?P<actions>[a-z0-9_, -]+)\]", flags=re.IGNORECASE
)
GIT_ACTION_ALIASES: dict[str, str] = {
    "stage": "add",
    "staging": "add",
    "checkout": "checkout",
    "switch": "switch",
    "commit": "commit",
    "push": "push",
    "pull": "pull",
    "fetch": "fetch",
    "merge": "merge",
    "rebase": "rebase",
    "restore": "restore",
    "reset": "reset",
    "clean": "clean",
    "stash": "stash",
    "tag": "tag",
    "branch": "branch",
    "cherry-pick": "cherry-pick",
    "revert": "revert",
    "apply": "apply",
    "am": "am",
    "config": "config",
    "remote": "remote",
    "worktree": "worktree",
    "submodule": "submodule",
    "all": "*",
    "*": "*",
}
REQUEST_CLAUSE_PREFIX = (
    r"(?:^|[.!?;\n]\s*|\b(?:und|dann|danach|anschließend|anschliessend|"
    r"and|then)\s+)"
)
POLITE_REQUEST_PREFIX = (
    r"\b(?:kannst du|könntest du|koenntest du|can you|could you)\s+"
    r"(?:bitte\s+|please\s+)?"
)


def compile_git_request_patterns(
    action_expression: str,
) -> tuple[re.Pattern[str], ...]:
    """Compile strict clause-start and polite-request forms for one Git action."""
    direct = re.compile(
        REQUEST_CLAUSE_PREFIX
        + r"(?:bitte\s+|please\s+)?(?:jetzt\s+|now\s+)?"
        + action_expression,
        flags=re.IGNORECASE,
    )
    polite = re.compile(
        POLITE_REQUEST_PREFIX + action_expression,
        flags=re.IGNORECASE,
    )
    return direct, polite


GIT_NATURAL_REQUEST_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "add": compile_git_request_patterns(r"(?:git\s+add|stage(?:e|en)?)\b"),
    "commit": compile_git_request_patterns(
        r"(?:git\s+)?commit(?:te|ten)?\b|create\s+(?:a\s+)?commit\b"
    ),
    "push": compile_git_request_patterns(r"(?:git\s+)?push(?:e|en)?\b"),
    "pull": compile_git_request_patterns(r"(?:git\s+)?pull(?:e|en)?\b"),
    "fetch": compile_git_request_patterns(r"(?:git\s+)?fetch(?:e|en)?\b"),
    "merge": compile_git_request_patterns(r"(?:git\s+)?merge(?:e|n)?\b"),
    "rebase": compile_git_request_patterns(r"(?:git\s+)?rebase(?:e|n)?\b"),
    "restore": compile_git_request_patterns(r"git\s+restore\b"),
    "reset": compile_git_request_patterns(r"git\s+reset\b"),
    "clean": compile_git_request_patterns(r"git\s+clean\b"),
    "stash": compile_git_request_patterns(r"(?:git\s+)?stash(?:e|en)?\b"),
    "tag": compile_git_request_patterns(
        r"(?:(?:create|delete)\s+(?:a\s+)?(?:new\s+)?tag|"
        r"(?:erstelle|erzeuge|lösche|loesche)\s+(?:einen\s+)?tag)\b"
    ),
    "branch": compile_git_request_patterns(
        r"(?:(?:create|delete|rename)\s+(?:a\s+)?(?:new\s+)?branch|"
        r"(?:erstelle|erzeuge|lösche|loesche|benenne)\s+"
        r"(?:einen\s+)?branch)\b"
    ),
    "checkout": compile_git_request_patterns(r"git\s+checkout\b"),
    "switch": compile_git_request_patterns(r"git\s+switch\b"),
    "cherry-pick": compile_git_request_patterns(r"(?:git\s+)?cherry-pick(?:e|en)?\b"),
    "revert": compile_git_request_patterns(r"git\s+revert\b"),
}

NEGATIVE_REQUEST_PATTERN = re.compile(
    r"\b(?:nicht|kein(?:e|en|er|es)?|ohne|never|do not|don't|without)\b",
    flags=re.IGNORECASE,
)


class HarnessError(RuntimeError):
    """Raised when harness configuration or execution is invalid."""


class GitClassification(StrEnum):
    """Conservative classification of one shell command."""

    NOT_GIT = "not_git"
    READ_ONLY = "read_only"
    MUTATING = "mutating"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class CommandResult:
    """Deterministic result of one quality-gate command."""

    command: str
    status: str
    returncode: int | None
    duration_seconds: float
    stdout: str
    stderr: str
    error: str | None = None


@dataclass(frozen=True)
class GateResult:
    """Complete quality-gate result."""

    status: str
    results: tuple[CommandResult, ...]
    log_path: str | None

    @property
    def passed(self) -> bool:
        """Return whether the gate is successful or intentionally disabled."""
        return self.status in {"passed", "disabled"}


@dataclass(frozen=True)
class HarnessConfig:
    """Validated repository-global harness configuration."""

    enabled: bool
    commands: tuple[str, ...]
    shell: tuple[str, ...]
    timeout_seconds: int
    max_output_characters: int
    max_repair_rounds: int
    log_directory: Path
    environment: dict[str, str]


@dataclass(frozen=True)
class GitInspection:
    """Classification plus the direct Git invocations found in a command."""

    classification: GitClassification
    invocations: tuple[str, ...]


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Shared Cursor/Codex policy and deterministic quality harness."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG,
        help="Harness JSON configuration path.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    check_parser = subparsers.add_parser("check", help="Run the quality gate once.")
    check_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit the complete result as JSON.",
    )

    hook_parser = subparsers.add_parser("hook", help="Handle one platform hook event.")
    hook_parser.add_argument(
        "--platform", choices=sorted(SUPPORTED_PLATFORMS), required=True
    )
    hook_parser.add_argument("--event", choices=sorted(SUPPORTED_EVENTS), required=True)

    configure_parser = subparsers.add_parser(
        "configure", help="Update simple repository-global harness settings."
    )
    configure_parser.add_argument(
        "--repair-rounds",
        type=int,
        help=(
            "Maximum automatic repair follow-ups after a failing stop gate. "
            "Zero disables automatic repairs."
        ),
    )
    enabled_group = configure_parser.add_mutually_exclusive_group()
    enabled_group.add_argument("--enable", action="store_true")
    enabled_group.add_argument("--disable", action="store_true")

    subparsers.add_parser("show-config", help="Print the validated effective config.")

    inspect_parser = subparsers.add_parser(
        "inspect-git", help="Classify a shell command for diagnostics and tests."
    )
    inspect_parser.add_argument("shell_command")
    return parser.parse_args(argv)


def _load_json_object(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise HarnessError(f"Missing JSON configuration: {path}")
    try:
        value: object = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise HarnessError(f"Invalid JSON in {path}: {error}") from error
    if not isinstance(value, dict):
        raise HarnessError(f"Expected a JSON object in {path}")
    return cast(dict[str, Any], value)


def _require_bool(mapping: Mapping[str, Any], key: str, default: bool) -> bool:
    value = mapping.get(key, default)
    if not isinstance(value, bool):
        raise HarnessError(f"config.{key} must be a boolean.")
    return value


def _require_non_negative_int(
    mapping: Mapping[str, Any], key: str, default: int
) -> int:
    value = mapping.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise HarnessError(f"config.{key} must be a non-negative integer.")
    if value < 0:
        raise HarnessError(f"config.{key} must be a non-negative integer.")
    return cast(int, value)


def _require_positive_int(mapping: Mapping[str, Any], key: str, default: int) -> int:
    value = _require_non_negative_int(mapping, key, default)
    if value == 0:
        raise HarnessError(f"config.{key} must be greater than zero.")
    return value


def _require_string_list(
    mapping: Mapping[str, Any], key: str, default: list[str]
) -> tuple[str, ...]:
    value = mapping.get(key, default)
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item.strip() for item in value
    ):
        raise HarnessError(f"config.{key} must be a list of non-empty strings.")
    return tuple(cast(list[str], value))


def _resolve_repo_path(raw_path: str) -> Path:
    candidate = Path(raw_path)
    if candidate.is_absolute():
        raise HarnessError("Harness-owned paths must be repository-relative.")
    resolved = (REPO_ROOT / candidate).resolve()
    if not resolved.is_relative_to(REPO_ROOT.resolve()):
        raise HarnessError(f"Harness path escapes repository root: {raw_path}")
    return resolved


def load_config(path: Path = DEFAULT_CONFIG) -> HarnessConfig:
    """Load and validate repository-global harness configuration."""
    data = _load_json_object(path)
    if data.get("version", 1) != 1:
        raise HarnessError("config.version must be 1.")

    quality_raw = data.get("quality_gate", {})
    repair_raw = data.get("repair", {})
    if not isinstance(quality_raw, dict):
        raise HarnessError("config.quality_gate must be an object.")
    if not isinstance(repair_raw, dict):
        raise HarnessError("config.repair must be an object.")
    quality = cast(dict[str, Any], quality_raw)
    repair = cast(dict[str, Any], repair_raw)

    raw_environment = quality.get("environment", {})
    if not isinstance(raw_environment, dict) or not all(
        isinstance(key, str) and isinstance(value, str)
        for key, value in raw_environment.items()
    ):
        raise HarnessError(
            "config.quality_gate.environment must map strings to strings."
        )

    log_directory_raw = quality.get("log_directory", ".agent-state/harness/logs")
    if not isinstance(log_directory_raw, str) or not log_directory_raw.strip():
        raise HarnessError(
            "config.quality_gate.log_directory must be a non-empty string."
        )

    return HarnessConfig(
        enabled=_require_bool(quality, "enabled", True),
        commands=_require_string_list(quality, "commands", []),
        shell=_require_string_list(quality, "shell", ["bash", "-lc"]),
        timeout_seconds=_require_positive_int(quality, "timeout_seconds", 1800),
        max_output_characters=_require_positive_int(
            quality, "max_output_characters", 12000
        ),
        max_repair_rounds=_require_non_negative_int(repair, "max_rounds", 1),
        log_directory=_resolve_repo_path(log_directory_raw),
        environment=cast(dict[str, str], raw_environment),
    )


def _run_command(command: str, config: HarnessConfig) -> CommandResult:
    started = time.monotonic()
    environment = os.environ.copy()
    environment.update(config.environment)
    try:
        result = subprocess.run(
            [*config.shell, command],
            cwd=REPO_ROOT,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
            timeout=config.timeout_seconds,
        )
        return CommandResult(
            command=command,
            status="passed" if result.returncode == 0 else "failed",
            returncode=result.returncode,
            duration_seconds=round(time.monotonic() - started, 3),
            stdout=result.stdout,
            stderr=result.stderr,
        )
    except subprocess.TimeoutExpired as error:
        stdout = error.stdout if isinstance(error.stdout, str) else ""
        stderr = error.stderr if isinstance(error.stderr, str) else ""
        return CommandResult(
            command=command,
            status="failed",
            returncode=None,
            duration_seconds=round(time.monotonic() - started, 3),
            stdout=stdout,
            stderr=stderr,
            error=f"Timed out after {config.timeout_seconds} seconds.",
        )
    except FileNotFoundError as error:
        return CommandResult(
            command=command,
            status="failed",
            returncode=None,
            duration_seconds=round(time.monotonic() - started, 3),
            stdout="",
            stderr="",
            error=f"Verification shell executable not found: {error.filename}",
        )
    except OSError as error:
        return CommandResult(
            command=command,
            status="failed",
            returncode=None,
            duration_seconds=round(time.monotonic() - started, 3),
            stdout="",
            stderr="",
            error=f"Could not start verification command: {error}",
        )


def _write_gate_log(results: Sequence[CommandResult], directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    timestamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    fd, raw_path = tempfile.mkstemp(
        prefix=f"quality-gate-{timestamp}-", suffix=".log", dir=directory
    )
    path = Path(raw_path)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        for index, result in enumerate(results, start=1):
            handle.write(f"=== COMMAND {index} ===\n{result.command}\n")
            handle.write(
                f"status={result.status} returncode={result.returncode} "
                f"duration_seconds={result.duration_seconds}\n"
            )
            if result.error:
                handle.write(f"error={result.error}\n")
            handle.write("--- stdout ---\n")
            handle.write(result.stdout)
            if result.stdout and not result.stdout.endswith("\n"):
                handle.write("\n")
            handle.write("--- stderr ---\n")
            handle.write(result.stderr)
            if result.stderr and not result.stderr.endswith("\n"):
                handle.write("\n")
            handle.write("\n")
    return path


def run_quality_gate(config: HarnessConfig) -> GateResult:
    """Run deterministic commands sequentially and stop at the first failure."""
    if not config.enabled:
        return GateResult(status="disabled", results=(), log_path=None)
    if not config.commands:
        result = CommandResult(
            command="<configuration>",
            status="failed",
            returncode=None,
            duration_seconds=0.0,
            stdout="",
            stderr="",
            error=(
                "Quality gate is enabled but config.quality_gate.commands is empty."
            ),
        )
        log_path = _write_gate_log((result,), config.log_directory)
        return GateResult(status="failed", results=(result,), log_path=str(log_path))

    results: list[CommandResult] = []
    for command in config.commands:
        result = _run_command(command, config)
        results.append(result)
        if result.status != "passed":
            break
    log_path = _write_gate_log(results, config.log_directory)
    status = "passed" if all(item.status == "passed" for item in results) else "failed"
    return GateResult(status=status, results=tuple(results), log_path=str(log_path))


def _tokenize_shell(command: str) -> list[str] | None:
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|()")
        lexer.whitespace_split = True
        lexer.commenters = ""
        return list(lexer)
    except ValueError:
        return None


def _split_shell_segments(tokens: Sequence[str]) -> list[list[str]]:
    segments: list[list[str]] = []
    current: list[str] = []
    for token in tokens:
        if token in SHELL_OPERATORS or all(char in ";&|()" for char in token):
            if current:
                segments.append(current)
                current = []
            continue
        current.append(token)
    if current:
        segments.append(current)
    return segments


def _basename(token: str) -> str:
    return Path(token).name


def _strip_prefix_wrappers(tokens: Sequence[str]) -> list[str]:
    remaining = list(tokens)
    while remaining:
        while remaining and ASSIGNMENT_PATTERN.fullmatch(remaining[0]):
            remaining.pop(0)
        if not remaining:
            return []
        executable = _basename(remaining[0])
        if executable == "env":
            remaining.pop(0)
            while remaining and (
                remaining[0].startswith("-")
                or ASSIGNMENT_PATTERN.fullmatch(remaining[0])
            ):
                option = remaining.pop(0)
                if option in {"-u", "--unset"} and remaining:
                    remaining.pop(0)
            continue
        if executable in EXECUTION_WRAPPERS:
            remaining.pop(0)
            if executable == "sudo":
                while remaining and remaining[0].startswith("-"):
                    option = remaining.pop(0)
                    if option in {"-u", "-g", "-h", "-p", "-C", "-T"} and remaining:
                        remaining.pop(0)
            continue
        break
    return remaining


def _git_subcommand_and_args(tokens: Sequence[str]) -> tuple[str | None, list[str]]:
    index = 1
    options_with_values = {
        "-C",
        "-c",
        "--config-env",
        "--exec-path",
        "--git-dir",
        "--namespace",
        "--super-prefix",
        "--work-tree",
    }
    while index < len(tokens):
        token = tokens[index]
        if token == "--":
            index += 1
            break
        option_name = token.split("=", 1)[0]
        if option_name in options_with_values:
            if "=" not in token:
                index += 1
            index += 1
            continue
        if token.startswith("-"):
            index += 1
            continue
        return token, list(tokens[index + 1 :])
    if index < len(tokens):
        return tokens[index], list(tokens[index + 1 :])
    return None, []


def _branch_is_read_only(args: Sequence[str]) -> bool:
    if not args:
        return True
    value_options = {"--contains", "--format", "--merged", "--no-merged", "--points-at"}
    flag_options = {
        "--all",
        "--color",
        "--ignore-case",
        "--list",
        "--remotes",
        "--show-current",
        "-a",
        "-r",
        "-v",
        "-vv",
    }
    index = 0
    saw_listing_flag = False
    while index < len(args):
        token = args[index]
        option = token.split("=", 1)[0]
        if option in value_options:
            saw_listing_flag = True
            if "=" not in token:
                index += 1
                if index >= len(args):
                    return False
        elif token in flag_options or token.startswith("--sort="):
            saw_listing_flag = True
        elif token.startswith("-"):
            return False
        else:
            # A positional branch name can create, rename, or delete depending on flags.
            return False
        index += 1
    return saw_listing_flag


def _config_is_read_only(args: Sequence[str]) -> bool:
    """Return whether ``git config`` arguments can only read configuration."""
    read_flags = {
        "--get",
        "--get-all",
        "--get-regexp",
        "--get-urlmatch",
        "--list",
        "--show-origin",
        "--show-scope",
        "-l",
    }
    mutating_flags = {
        "--add",
        "--edit",
        "--remove-section",
        "--rename-section",
        "--replace-all",
        "--unset",
        "--unset-all",
        "-e",
    }
    options_with_values = {"--file", "--blob", "--type"}
    positional: list[str] = []
    saw_read_flag = False
    index = 0
    while index < len(args):
        token = args[index]
        option = token.split("=", 1)[0]
        if option in mutating_flags:
            return False
        if option in read_flags:
            saw_read_flag = True
        elif option in options_with_values:
            if "=" not in token:
                index += 1
                if index >= len(args):
                    return False
        elif token.startswith("-"):
            # Scope, formatting, and inclusion options do not mutate by themselves.
            pass
        else:
            positional.append(token)
        index += 1

    if saw_read_flag:
        return True
    # ``git config key`` reads; a second positional value writes. No arguments merely
    # prints usage and cannot mutate repository or user configuration.
    return len(positional) <= 1


def _remote_is_read_only(args: Sequence[str]) -> bool:
    if not args:
        return True
    if args[0] in {"-v", "--verbose"}:
        return len(args) == 1
    return args[0] in {"get-url", "show"}


def _tag_is_read_only(args: Sequence[str]) -> bool:
    if not args:
        return True
    return all(
        arg in {"-l", "--list", "-n", "--contains", "--merged", "--no-merged"}
        or arg.startswith(("--format=", "--points-at=", "--sort="))
        for arg in args
    )


def _classify_direct_git(tokens: Sequence[str]) -> GitClassification:
    subcommand, args = _git_subcommand_and_args(tokens)
    if subcommand is None:
        return GitClassification.READ_ONLY
    if subcommand in READ_ONLY_GIT_SUBCOMMANDS:
        return GitClassification.READ_ONLY
    if subcommand == "branch":
        return (
            GitClassification.READ_ONLY
            if _branch_is_read_only(args)
            else GitClassification.MUTATING
        )
    if subcommand == "config":
        return (
            GitClassification.READ_ONLY
            if _config_is_read_only(args)
            else GitClassification.MUTATING
        )
    if subcommand == "remote":
        return (
            GitClassification.READ_ONLY
            if _remote_is_read_only(args)
            else GitClassification.MUTATING
        )
    if subcommand == "tag":
        return (
            GitClassification.READ_ONLY
            if _tag_is_read_only(args)
            else GitClassification.MUTATING
        )
    return GitClassification.MUTATING


def _inspect_segment(tokens: Sequence[str], depth: int) -> GitInspection:
    if depth > 4:
        return GitInspection(GitClassification.UNKNOWN, ())
    remaining = _strip_prefix_wrappers(tokens)
    if not remaining:
        return GitInspection(GitClassification.NOT_GIT, ())
    executable = _basename(remaining[0])
    if executable in SHELL_WRAPPERS:
        for index, token in enumerate(remaining[1:], start=1):
            if token in {"-c", "-lc", "-cl"} and index + 1 < len(remaining):
                return inspect_shell_command(remaining[index + 1], depth=depth + 1)
        return GitInspection(GitClassification.NOT_GIT, ())
    if executable != "git":
        return GitInspection(GitClassification.NOT_GIT, ())
    classification = _classify_direct_git(remaining)
    return GitInspection(classification, (shlex.join(remaining),))


def inspect_shell_command(command: str, *, depth: int = 0) -> GitInspection:
    """Conservatively classify all direct Git invocations in a shell command."""
    tokens = _tokenize_shell(command)
    if tokens is None:
        classification = (
            GitClassification.UNKNOWN
            if BARE_GIT_PATTERN.search(command)
            else GitClassification.NOT_GIT
        )
        return GitInspection(classification, ())

    inspections = [
        _inspect_segment(segment, depth) for segment in _split_shell_segments(tokens)
    ]
    invocations = tuple(
        invocation
        for inspection in inspections
        for invocation in inspection.invocations
    )
    classifications = {inspection.classification for inspection in inspections}
    if GitClassification.MUTATING in classifications:
        return GitInspection(GitClassification.MUTATING, invocations)
    if GitClassification.UNKNOWN in classifications:
        return GitInspection(GitClassification.UNKNOWN, invocations)
    if GitClassification.READ_ONLY in classifications:
        return GitInspection(GitClassification.READ_ONLY, invocations)
    if (
        BARE_GIT_PATTERN.search(command) or GIT_METADATA_PATTERN.search(command)
    ) and not invocations:
        # A non-shell wrapper may execute Git dynamically, and direct access to
        # `.git/` metadata can bypass normal Git command policy. Fail closed.
        return GitInspection(GitClassification.UNKNOWN, ())
    return GitInspection(GitClassification.NOT_GIT, ())


def git_actions_from_inspection(inspection: GitInspection) -> frozenset[str]:
    """Return normalized Git subcommands required by a classified shell command."""
    actions: set[str] = set()
    for invocation in inspection.invocations:
        try:
            tokens = shlex.split(invocation, posix=True)
        except ValueError:
            actions.add("*")
            continue
        subcommand, _ = _git_subcommand_and_args(tokens)
        actions.add(subcommand or "*")
    if not actions and inspection.classification in {
        GitClassification.MUTATING,
        GitClassification.UNKNOWN,
    }:
        actions.add("*")
    return frozenset(actions)


def _request_match_is_negated(prompt: str, start: int, end: int) -> bool:
    """Return whether a nearby explicit negation applies to a request match."""
    window_start = max(0, start - 40)
    window_end = min(len(prompt), end + 20)
    return NEGATIVE_REQUEST_PATTERN.search(prompt[window_start:window_end]) is not None


def authorized_git_actions_from_prompt(prompt: str) -> frozenset[str]:
    """Extract conservative current-turn Git authorization from a user prompt.

    The explicit ``[git:commit,push]`` marker is deterministic and always preferred.
    A small set of unambiguous German/English imperative forms is also recognized.
    Merely mentioning an operation, asking about it, or negating it does not grant
    permission.
    """
    actions: set[str] = set()
    for marker in GIT_AUTHORIZATION_MARKER.finditer(prompt):
        for raw_action in re.split(r"[, ]+", marker.group("actions")):
            normalized = GIT_ACTION_ALIASES.get(raw_action.strip().lower())
            if normalized:
                actions.add(normalized)

    for action, patterns in GIT_NATURAL_REQUEST_PATTERNS.items():
        for pattern in patterns:
            match = pattern.search(prompt)
            if match is None or _request_match_is_negated(
                prompt, match.start(), match.end()
            ):
                continue
            # Questions and explanatory requests are not authorizations unless the
            # deterministic marker was used.
            prefix = prompt[max(0, match.start() - 60) : match.start()].lower()
            if re.search(
                r"(?:warum|wieso|wie funktioniert|what is|why|how does)\s*$",
                prefix,
            ):
                continue
            actions.add(action)
            break
    return frozenset(actions)


def _gate_failure_message(result: GateResult, config: HarnessConfig) -> str:
    failed = next((item for item in result.results if item.status != "passed"), None)
    if failed is None:
        return "The deterministic quality gate failed without a command result."
    sections = [
        "The deterministic repository quality gate failed.",
        f"Command: {failed.command}",
        f"Exit code: {failed.returncode}",
    ]
    if failed.error:
        sections.append(f"Error: {failed.error}")
    output = "\n".join(
        part for part in (failed.stdout.strip(), failed.stderr.strip()) if part
    )
    if output:
        available = max(1000, config.max_output_characters - sum(map(len, sections)))
        if len(output) > available:
            half = available // 2
            output = (
                output[:half]
                + "\n... output truncated; inspect the full log ...\n"
                + output[-half:]
            )
        sections.append("Relevant output:\n" + output)
    if result.log_path:
        sections.append(f"Full log: {result.log_path}")
    sections.append(
        "Repair only the reported in-scope failures. Do not perform Git mutations."
    )
    return "\n\n".join(sections)


def _read_hook_input() -> dict[str, Any]:
    raw = sys.stdin.read()
    if not raw.strip():
        return {}
    try:
        value: object = json.loads(raw)
    except json.JSONDecodeError as error:
        raise HarnessError(f"Hook input is not valid JSON: {error}") from error
    if not isinstance(value, dict):
        raise HarnessError("Hook input must be a JSON object.")
    return cast(dict[str, Any], value)


def _execution_mode() -> str:
    value = os.environ.get("AGENT_HARNESS_MODE", "interactive").strip().lower()
    if value not in {"interactive", "autonomous"}:
        raise HarnessError("AGENT_HARNESS_MODE must be 'interactive' or 'autonomous'.")
    return value


def _git_policy_reason(mode: str, inspection: GitInspection) -> str:
    operation = (
        inspection.invocations[0]
        if inspection.invocations
        else "unclassified Git operation"
    )
    if mode == "autonomous":
        return (
            f"Blocked {operation}: autonomous work-package runs may inspect Git but "
            "may never mutate it. Commit, branch, merge, restore, reset, clean, pull, "
            "fetch, and push are separate user-controlled actions."
        )
    return (
        f"Approval required for {operation}: repository Git mutations are allowed only "
        "after an explicit user request in the current task."
    )


def _cursor_before_shell(payload: Mapping[str, Any]) -> dict[str, Any]:
    command = payload.get("command", "")
    if not isinstance(command, str):
        raise HarnessError(
            "Cursor beforeShellExecution input.command must be a string."
        )
    inspection = inspect_shell_command(command)
    if inspection.classification in {
        GitClassification.NOT_GIT,
        GitClassification.READ_ONLY,
    }:
        return {"permission": "allow"}
    mode = _execution_mode()
    reason = _git_policy_reason(mode, inspection)
    return {
        "permission": "deny" if mode == "autonomous" else "ask",
        "user_message": reason,
        "agent_message": reason,
    }


def _hook_identity(payload: Mapping[str, Any]) -> tuple[str, str]:
    """Return stable session/turn identifiers from Codex hook input."""
    session = payload.get("session_id")
    turn = payload.get("turn_id")
    session_value = (
        session if isinstance(session, str) and session else "unknown-session"
    )
    turn_value = turn if isinstance(turn, str) and turn else "unknown-turn"
    return session_value, turn_value


def _git_authorization_file() -> Path:
    return DEFAULT_STATE_DIR / "codex-git-authorizations.json"


def _load_git_authorizations() -> dict[str, frozenset[str]]:
    path = _git_authorization_file()
    if not path.exists():
        return {}
    try:
        value: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(value, dict):
        return {}
    output: dict[str, frozenset[str]] = {}
    for key, actions in value.items():
        if not isinstance(key, str) or not isinstance(actions, list):
            continue
        if all(isinstance(action, str) for action in actions):
            output[key] = frozenset(cast(list[str], actions))
    return output


def _save_git_authorizations(state: Mapping[str, frozenset[str]]) -> None:
    path = _git_authorization_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    serializable = {key: sorted(actions) for key, actions in sorted(state.items())}
    temporary.write_text(json.dumps(serializable, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _codex_turn_key(payload: Mapping[str, Any]) -> str:
    session, turn = _hook_identity(payload)
    return f"{session}:{turn}"


def _codex_user_prompt(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Persist current-turn Git authorization derived only from the user prompt."""
    prompt = payload.get("prompt", "")
    if not isinstance(prompt, str):
        raise HarnessError("Codex UserPromptSubmit input.prompt must be a string.")
    key = _codex_turn_key(payload)
    state = _load_git_authorizations()
    state[key] = authorized_git_actions_from_prompt(prompt)
    if len(state) > 200:
        state = dict(list(state.items())[-100:])
    _save_git_authorizations(state)
    return {}


def _codex_pre_tool(payload: Mapping[str, Any]) -> dict[str, Any] | None:
    tool_name = payload.get("tool_name")
    if tool_name != "Bash":
        return None
    tool_input = payload.get("tool_input", {})
    if not isinstance(tool_input, dict):
        raise HarnessError("Codex PreToolUse tool_input must be an object.")
    command = tool_input.get("command", "")
    if not isinstance(command, str):
        raise HarnessError("Codex Bash tool_input.command must be a string.")
    inspection = inspect_shell_command(command)
    if inspection.classification in {
        GitClassification.NOT_GIT,
        GitClassification.READ_ONLY,
    }:
        return None

    mode = _execution_mode()
    if mode == "autonomous":
        reason = _git_policy_reason("autonomous", inspection)
    else:
        required_actions = git_actions_from_inspection(inspection)
        authorized = _load_git_authorizations().get(
            _codex_turn_key(payload), frozenset()
        )
        if "*" in authorized or required_actions.issubset(authorized):
            # Direct commands that require escalation are still covered by the
            # project-local prompt rules, providing a second explicit approval.
            return None
        required_text = ", ".join(sorted(required_actions)) or "unknown"
        reason = (
            "Blocked Git mutation because the current user prompt did not explicitly "
            f"authorize: {required_text}. Ask the user to request the operation. For "
            "unambiguous machine-readable authorization, the user may include "
            f"`[git:{required_text}]` in the prompt."
        )
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }


def _repair_state_file() -> Path:
    return DEFAULT_STATE_DIR / "codex-repair-state.json"


def _load_repair_state() -> dict[str, int]:
    path = _repair_state_file()
    if not path.exists():
        return {}
    try:
        value: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(value, dict):
        return {}
    return {
        str(key): int(count)
        for key, count in value.items()
        if isinstance(count, int) and not isinstance(count, bool) and count >= 0
    }


def _save_repair_state(state: Mapping[str, int]) -> None:
    path = _repair_state_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(dict(sorted(state.items())), indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _codex_repair_key(payload: Mapping[str, Any]) -> str:
    session, _ = _hook_identity(payload)
    return session


def _cursor_stop(payload: Mapping[str, Any], config: HarnessConfig) -> dict[str, Any]:
    if payload.get("status", "completed") != "completed":
        return {}
    result = run_quality_gate(config)
    if result.passed:
        return {}
    loop_count = payload.get("loop_count", 0)
    if isinstance(loop_count, bool) or not isinstance(loop_count, int):
        loop_count = 0
    message = _gate_failure_message(result, config)
    if loop_count < config.max_repair_rounds:
        return {"followup_message": message}
    print(
        f"Quality gate remains red after {config.max_repair_rounds} automatic "
        f"repair round(s). {result.log_path or ''}",
        file=sys.stderr,
    )
    return {}


def _codex_stop(payload: Mapping[str, Any], config: HarnessConfig) -> dict[str, Any]:
    key = _codex_repair_key(payload)
    state = _load_repair_state()
    state_changed = False
    if payload.get("stop_hook_active") is not True and key in state:
        # A normal user turn starts a new bounded repair cycle. Codex continuation
        # prompts set stop_hook_active=true, even if the active turn id changes.
        del state[key]
        state_changed = True
    result = run_quality_gate(config)
    if result.passed:
        if key in state:
            del state[key]
            state_changed = True
        if state_changed:
            _save_repair_state(state)
        return {"continue": True}

    completed_repairs = state.get(key, 0)
    message = _gate_failure_message(result, config)
    if completed_repairs < config.max_repair_rounds:
        state[key] = completed_repairs + 1
        # Keep the state bounded without relying on unstable transcript formats.
        if len(state) > 200:
            state = dict(list(state.items())[-100:])
        _save_repair_state(state)
        return {"decision": "block", "reason": message}

    return {
        "continue": True,
        "systemMessage": (
            "The quality gate remains red after the repository-configured maximum "
            f"of {config.max_repair_rounds} automatic repair round(s). "
            f"Inspect {result.log_path or 'the harness log'} before treating the task "
            "as complete."
        ),
    }


def handle_hook(
    *, platform: str, event: str, payload: Mapping[str, Any], config: HarnessConfig
) -> dict[str, Any] | None:
    """Handle one Cursor or Codex hook with shared policy logic."""
    if platform == "cursor" and event == "before-shell-execution":
        return _cursor_before_shell(payload)
    if platform == "codex" and event == "user-prompt-submit":
        return _codex_user_prompt(payload)
    if platform == "codex" and event == "pre-tool-use":
        return _codex_pre_tool(payload)
    if event == "stop":
        return (
            _cursor_stop(payload, config)
            if platform == "cursor"
            else _codex_stop(payload, config)
        )
    raise HarnessError(f"Unsupported hook combination: {platform}/{event}")


def _atomic_update_config(
    path: Path,
    *,
    repair_rounds: int | None,
    enabled: bool | None,
) -> None:
    data = _load_json_object(path)
    if repair_rounds is not None:
        if repair_rounds < 0:
            raise HarnessError("--repair-rounds must be zero or greater.")
        repair = data.setdefault("repair", {})
        if not isinstance(repair, dict):
            raise HarnessError("config.repair must be an object.")
        repair["max_rounds"] = repair_rounds
    if enabled is not None:
        quality = data.setdefault("quality_gate", {})
        if not isinstance(quality, dict):
            raise HarnessError("config.quality_gate must be an object.")
        quality["enabled"] = enabled
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _print_gate_human(result: GateResult) -> None:
    print(f"QUALITY GATE: {result.status.upper()}")
    for item in result.results:
        print(
            f"  {item.status.upper():7} {item.duration_seconds:8.3f}s  {item.command}"
        )
        if item.error:
            print(f"    {item.error}")
    if result.log_path:
        print(f"Log: {result.log_path}")


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    args = parse_args(argv)
    config_path = args.config.expanduser().resolve()
    try:
        if args.command == "configure":
            enabled: bool | None = None
            if args.enable:
                enabled = True
            elif args.disable:
                enabled = False
            if args.repair_rounds is None and enabled is None:
                raise HarnessError(
                    "configure requires --repair-rounds, --enable, or --disable."
                )
            _atomic_update_config(
                config_path,
                repair_rounds=args.repair_rounds,
                enabled=enabled,
            )
            effective = load_config(config_path)
            print(
                "Updated harness configuration: "
                f"enabled={effective.enabled}, "
                f"max_repair_rounds={effective.max_repair_rounds}"
            )
            return 0

        config = load_config(config_path)
        if args.command == "show-config":
            print(
                json.dumps(
                    {
                        "enabled": config.enabled,
                        "commands": list(config.commands),
                        "shell": list(config.shell),
                        "timeout_seconds": config.timeout_seconds,
                        "max_output_characters": config.max_output_characters,
                        "max_repair_rounds": config.max_repair_rounds,
                        "log_directory": str(config.log_directory),
                        "environment": config.environment,
                    },
                    indent=2,
                )
            )
            return 0
        if args.command == "inspect-git":
            inspection = inspect_shell_command(args.shell_command)
            print(
                json.dumps(
                    {
                        "classification": inspection.classification.value,
                        "invocations": list(inspection.invocations),
                    },
                    indent=2,
                )
            )
            return 0
        if args.command == "check":
            result = run_quality_gate(config)
            if args.json:
                print(
                    json.dumps(
                        {
                            "status": result.status,
                            "results": [asdict(item) for item in result.results],
                            "log_path": result.log_path,
                        }
                    )
                )
            else:
                _print_gate_human(result)
            return 0 if result.passed else 1
        if args.command == "hook":
            payload = _read_hook_input()
            response = handle_hook(
                platform=args.platform,
                event=args.event,
                payload=payload,
                config=config,
            )
            if response is not None:
                print(json.dumps(response))
            return 0
        raise HarnessError(f"Unknown command: {args.command}")
    except (HarnessError, OSError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
