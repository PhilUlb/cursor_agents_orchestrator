#!/usr/bin/env python3
"""Pre-uv smoke test for the Cursor/Codex hook bootstrap path.

Run this file with the same unpinned ``python3`` that platform hooks resolve from
PATH, before ``uv sync`` and without a virtual environment:

    python3 .tools/work-package-orchestrator/tests/test_hook_bootstrap.py

The script uses only the standard library. pytest can collect the same checks
after the orchestrator tooling environment exists.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
HARNESS_PATH = REPO_ROOT / ".tools/agent-harness/harness.py"
CURSOR_HOOKS_PATH = REPO_ROOT / ".cursor/hooks.json"
CURSOR_TEMPLATE_PATH = (
    REPO_ROOT / ".tools/agent-harness/templates/cursor/.cursor/hooks.json"
)
CODEX_TEMPLATE_PATH = (
    REPO_ROOT / ".tools/agent-harness/templates/codex/.codex/hooks.json"
)
HOOK_COMMAND = [
    sys.executable,
    str(HARNESS_PATH),
    "hook",
    "--platform",
    "cursor",
    "--event",
    "before-shell-execution",
]
HARNESS_RELATIVE = ".tools/agent-harness/harness.py"


def _load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def _command_strings(value: object) -> list[str]:
    commands: list[str] = []
    if isinstance(value, dict):
        raw_command = value.get("command")
        if isinstance(raw_command, str):
            commands.append(raw_command)
        for nested in value.values():
            commands.extend(_command_strings(nested))
    elif isinstance(value, list):
        for item in value:
            commands.extend(_command_strings(item))
    return commands


def _assert_portable_python3_command(command: str) -> None:
    stripped = command.strip()
    assert stripped.startswith("python3 "), command
    assert HARNESS_RELATIVE in command, command
    assert ".venv" not in command, command
    assert "uv run" not in command, command
    first_token = stripped.split()[0]
    assert first_token == "python3", command
    assert not first_token.startswith("/"), command
    assert "\\" not in first_token, command


def _run_hook(*, stdin: bytes | None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        HOOK_COMMAND,
        cwd=REPO_ROOT,
        input=None if stdin is None else stdin.decode("utf-8"),
        stdin=subprocess.DEVNULL if stdin is None else None,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def _assert_hook_succeeded(
    result: subprocess.CompletedProcess[str],
) -> dict[str, object]:
    combined = f"{result.stdout}\n{result.stderr}"
    assert result.returncode == 0, combined
    assert "Traceback" not in combined, combined
    assert "ERROR:" not in result.stderr, result.stderr
    payload = json.loads(result.stdout)
    assert isinstance(payload, dict), result.stdout
    return payload


def test_materialized_cursor_hooks_call_shared_harness() -> None:
    data = _load_json(CURSOR_HOOKS_PATH)
    assert isinstance(data, dict)
    hooks = data["hooks"]
    assert isinstance(hooks, dict)
    before_shell = hooks["beforeShellExecution"]
    assert isinstance(before_shell, list)
    assert before_shell, "beforeShellExecution hook is missing"
    commands = _command_strings(before_shell)
    assert commands, "beforeShellExecution command is missing"
    for command in commands:
        _assert_portable_python3_command(command)
        assert "--event before-shell-execution" in command
    assert any(
        isinstance(entry, dict) and entry.get("failClosed") is True
        for entry in before_shell
    )


def test_hook_templates_stay_portable_and_shared() -> None:
    for path in (CURSOR_TEMPLATE_PATH, CODEX_TEMPLATE_PATH):
        data = _load_json(path)
        commands = _command_strings(data)
        assert commands, f"no hook commands in {path}"
        for command in commands:
            _assert_portable_python3_command(command)


def test_cursor_before_shell_execution_allows_readonly_git() -> None:
    payload = json.dumps({"command": "git status --short"}).encode("utf-8")
    result = _run_hook(stdin=payload)
    response = _assert_hook_succeeded(result)
    assert response.get("permission") == "allow", result.stdout


def test_cursor_before_shell_execution_accepts_empty_stdin() -> None:
    result = _run_hook(stdin=None)
    _assert_hook_succeeded(result)


def main() -> int:
    tests = (
        test_materialized_cursor_hooks_call_shared_harness,
        test_hook_templates_stay_portable_and_shared,
        test_cursor_before_shell_execution_allows_readonly_git,
        test_cursor_before_shell_execution_accepts_empty_stdin,
    )
    for test in tests:
        test()
    print("hook bootstrap ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
