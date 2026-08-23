from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
HARNESS_PATH = REPO_ROOT / ".tools/agent-harness/harness.py"
DEFAULT_HARNESS_CONFIG = REPO_ROOT / ".tools/agent-harness/config/harness.json"
ORCHESTRATOR_RUFF_CONFIG = "--config .tools/work-package-orchestrator/pyproject.toml"
ORCHESTRATOR_MYPY_CONFIG = (
    "--config-file .tools/work-package-orchestrator/pyproject.toml"
)
ORCHESTRATOR_PYTEST_CONFIG = "-c .tools/work-package-orchestrator/pyproject.toml"
DEFAULT_MYPY_TARGETS = (
    ".tools/agent-harness/harness.py",
    "install_agent_tooling.py",
    "import_agent_bundle.py",
    "import_chatgpt_bundle.py",
    ".tools/work-package-orchestrator/apply_to_repo.py",
    ".tools/work-package-orchestrator/apply_project_bundle.py",
    ".tools/work-package-orchestrator/run_work_packages.py",
)


def load_harness() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "agent_harness_under_test", HARNESS_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("git status --short", "read_only"),
        ("cd src && git diff --stat", "read_only"),
        ("git config user.name", "read_only"),
        ("git config --global --get user.name", "read_only"),
        ("git config user.name Alice", "mutating"),
        ("git commit -m test", "mutating"),
        ("bash -lc 'git reset --hard'", "mutating"),
        ("env FOO=bar git push origin main", "mutating"),
        ("python -c \"print('git commit')\"", "unknown"),
        ("python -c \"print('hello')\"", "not_git"),
        ("rm -rf .git", "unknown"),
    ],
)
def test_git_classification(command: str, expected: str) -> None:
    harness = load_harness()

    inspection = harness.inspect_shell_command(command)

    assert inspection.classification.value == expected


def build_config(harness: ModuleType, tmp_path: Path, max_rounds: int = 1) -> object:
    return harness.HarnessConfig(
        enabled=True,
        commands=("python3 -c \"print('ok')\"",),
        shell=("bash", "-lc"),
        timeout_seconds=30,
        max_output_characters=4000,
        max_repair_rounds=max_rounds,
        log_directory=tmp_path / "logs",
        environment={},
    )


def test_cursor_git_mutation_asks_interactively_and_denies_autonomously(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    harness = load_harness()
    config = build_config(harness, tmp_path)
    payload = {"command": "git restore src/example.py"}

    monkeypatch.setenv("AGENT_HARNESS_MODE", "interactive")
    interactive = harness.handle_hook(
        platform="cursor",
        event="before-shell-execution",
        payload=payload,
        config=config,
    )
    monkeypatch.setenv("AGENT_HARNESS_MODE", "autonomous")
    autonomous = harness.handle_hook(
        platform="cursor",
        event="before-shell-execution",
        payload=payload,
        config=config,
    )

    assert interactive["permission"] == "ask"
    assert autonomous["permission"] == "deny"


def test_codex_pre_tool_requires_current_turn_user_authorization(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    harness = load_harness()
    config = build_config(harness, tmp_path)
    monkeypatch.setattr(harness, "DEFAULT_STATE_DIR", tmp_path / "state")
    payload = {
        "session_id": "session",
        "turn_id": "turn",
        "tool_name": "Bash",
        "tool_input": {"command": "git push origin main"},
    }

    monkeypatch.setenv("AGENT_HARNESS_MODE", "interactive")
    blocked = harness.handle_hook(
        platform="codex",
        event="pre-tool-use",
        payload=payload,
        config=config,
    )
    harness.handle_hook(
        platform="codex",
        event="user-prompt-submit",
        payload={
            "session_id": "session",
            "turn_id": "turn",
            "prompt": "Pushe die Änderungen auf den aktuellen Remote-Branch.",
        },
        config=config,
    )
    allowed = harness.handle_hook(
        platform="codex",
        event="pre-tool-use",
        payload=payload,
        config=config,
    )

    assert blocked["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert allowed is None

    monkeypatch.setenv("AGENT_HARNESS_MODE", "autonomous")
    autonomous = harness.handle_hook(
        platform="codex",
        event="pre-tool-use",
        payload=payload,
        config=config,
    )
    assert autonomous["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_git_authorization_marker_and_negation() -> None:
    harness = load_harness()

    assert harness.authorized_git_actions_from_prompt(
        "Bitte veröffentlichen. [git:commit,push]"
    ) == frozenset({"commit", "push"})
    assert "commit" not in harness.authorized_git_actions_from_prompt(
        "Bitte nicht committen; ich möchte nur den Diff sehen."
    )
    assert harness.authorized_git_actions_from_prompt(
        "Committe die Änderungen und pushe danach."
    ) == frozenset({"commit", "push"})
    assert harness.authorized_git_actions_from_prompt(
        "Kannst du bitte committen?"
    ) == frozenset({"commit"})
    assert not harness.authorized_git_actions_from_prompt(
        "Warum ist der Push fehlgeschlagen?"
    )
    assert not harness.authorized_git_actions_from_prompt(
        "Der Commit ist fehlgeschlagen; bitte nur analysieren."
    )


def test_codex_stop_honors_single_repo_global_repair_round(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    harness = load_harness()
    config = build_config(harness, tmp_path, max_rounds=1)
    failed = harness.GateResult(
        status="failed",
        results=(
            harness.CommandResult(
                command="ruff check .",
                status="failed",
                returncode=1,
                duration_seconds=0.1,
                stdout="",
                stderr="lint failure",
            ),
        ),
        log_path=str(tmp_path / "gate.log"),
    )
    monkeypatch.setattr(harness, "DEFAULT_STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(harness, "run_quality_gate", lambda _: failed)
    payload = {"session_id": "s", "turn_id": "t"}

    first = harness.handle_hook(
        platform="codex", event="stop", payload=payload, config=config
    )
    second = harness.handle_hook(
        platform="codex",
        event="stop",
        payload={**payload, "stop_hook_active": True, "turn_id": "continuation"},
        config=config,
    )

    assert first["decision"] == "block"
    assert "quality gate failed" in first["reason"].lower()
    assert second["continue"] is True
    assert "1 automatic repair" in second["systemMessage"]


def test_default_harness_ruff_commands_use_orchestrator_config() -> None:
    config = json.loads(DEFAULT_HARNESS_CONFIG.read_text(encoding="utf-8"))
    commands = config["quality_gate"]["commands"]
    ruff_commands = [
        command for command in commands if " ruff format --check " in command
    ] + [command for command in commands if " ruff check " in command]
    assert len(ruff_commands) == 2
    for command in ruff_commands:
        assert ORCHESTRATOR_RUFF_CONFIG in command
        assert "install_agent_tooling.py" in command
        assert "import_agent_bundle.py" in command


def test_default_harness_mypy_command_uses_orchestrator_config() -> None:
    config = json.loads(DEFAULT_HARNESS_CONFIG.read_text(encoding="utf-8"))
    mypy_commands = [
        command for command in config["quality_gate"]["commands"] if " mypy " in command
    ]
    assert len(mypy_commands) == 1
    command = mypy_commands[0]
    assert ORCHESTRATOR_MYPY_CONFIG in command
    for target in DEFAULT_MYPY_TARGETS:
        assert target in command


def test_default_harness_pytest_command_uses_orchestrator_config() -> None:
    config = json.loads(DEFAULT_HARNESS_CONFIG.read_text(encoding="utf-8"))
    pytest_commands = [
        command
        for command in config["quality_gate"]["commands"]
        if " pytest " in command
    ]
    assert len(pytest_commands) == 1
    command = pytest_commands[0]
    assert ORCHESTRATOR_PYTEST_CONFIG in command
    assert ".tools/work-package-orchestrator/tests" in command


def test_quality_gate_runs_deterministically_and_writes_log(tmp_path: Path) -> None:
    harness = load_harness()
    config = build_config(harness, tmp_path)

    result = harness.run_quality_gate(config)

    assert result.status == "passed"
    assert result.results[0].stdout == "ok\n"
    assert result.log_path is not None
    assert Path(result.log_path).is_file()


def test_configure_updates_only_repo_global_repair_value(tmp_path: Path) -> None:
    harness = load_harness()
    config_path = tmp_path / "harness.json"
    config_path.write_text(
        json.dumps(
            {
                "version": 1,
                "repair": {"max_rounds": 1},
                "quality_gate": {
                    "enabled": False,
                    "commands": [],
                    "shell": ["bash", "-lc"],
                    "timeout_seconds": 30,
                    "max_output_characters": 1000,
                    "log_directory": ".agent-state/harness/logs",
                    "environment": {},
                },
            }
        ),
        encoding="utf-8",
    )

    harness._atomic_update_config(config_path, repair_rounds=3, enabled=None)

    updated = json.loads(config_path.read_text(encoding="utf-8"))
    assert updated["repair"]["max_rounds"] == 3
    assert updated["quality_gate"]["enabled"] is False


def test_codex_new_user_turn_starts_a_fresh_repair_cycle(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    harness = load_harness()
    config = build_config(harness, tmp_path, max_rounds=1)
    failed = harness.GateResult(
        status="failed",
        results=(
            harness.CommandResult(
                command="mypy src",
                status="failed",
                returncode=1,
                duration_seconds=0.1,
                stdout="",
                stderr="type failure",
            ),
        ),
        log_path=str(tmp_path / "gate.log"),
    )
    monkeypatch.setattr(harness, "DEFAULT_STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(harness, "run_quality_gate", lambda _: failed)

    first = harness.handle_hook(
        platform="codex",
        event="stop",
        payload={"session_id": "session", "turn_id": "turn-1"},
        config=config,
    )
    capped = harness.handle_hook(
        platform="codex",
        event="stop",
        payload={
            "session_id": "session",
            "turn_id": "turn-1-continuation",
            "stop_hook_active": True,
        },
        config=config,
    )
    fresh_turn = harness.handle_hook(
        platform="codex",
        event="stop",
        payload={"session_id": "session", "turn_id": "turn-2"},
        config=config,
    )

    assert first["decision"] == "block"
    assert capped["continue"] is True
    assert fresh_turn["decision"] == "block"


def test_codex_successful_new_turn_clears_stale_repair_state(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    harness = load_harness()
    config = build_config(harness, tmp_path, max_rounds=1)
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    state_file = state_dir / "codex-repair-state.json"
    state_file.write_text(json.dumps({"session": 1}), encoding="utf-8")
    passed = harness.GateResult(status="passed", results=(), log_path=None)
    monkeypatch.setattr(harness, "DEFAULT_STATE_DIR", state_dir)
    monkeypatch.setattr(harness, "run_quality_gate", lambda _: passed)

    result = harness.handle_hook(
        platform="codex",
        event="stop",
        payload={"session_id": "session", "stop_hook_active": False},
        config=config,
    )

    assert result["continue"] is True
    assert json.loads(state_file.read_text(encoding="utf-8")) == {}
