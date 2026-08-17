from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

TOOL_ROOT = Path(__file__).resolve().parents[1]
RUNNER_PATH = TOOL_ROOT / "run_work_packages.py"


def load_runner() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "orchestrator_v2_under_test", RUNNER_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_v2_cursor_and_codex_configs_load() -> None:
    runner = load_runner()

    cursor = runner.load_config(TOOL_ROOT / "config/orchestrator.json")
    codex = runner.load_config(TOOL_ROOT / "config/orchestrator.codex.example.json")

    assert cursor.provider == "cursor"
    assert cursor.prompt_via_stdin is False
    assert "auto" in cursor.cursor_command
    assert codex.provider == "codex"
    assert codex.prompt_via_stdin is True
    assert codex.agent_command[-1] == "-"


def test_legacy_cursor_config_remains_readable(tmp_path: Path) -> None:
    runner = load_runner()
    config = tmp_path / "legacy.json"
    config.write_text(
        json.dumps(
            {
                "cursor_command": ["agent", "--print", "--model", "auto"],
                "prompt_via_stdin": False,
                "prompt_template": "config/work-package-prompt.md",
                "verification_shell": ["bash", "-lc"],
            }
        ),
        encoding="utf-8",
    )

    loaded = runner.load_config(config)

    assert loaded.provider == "cursor"
    assert loaded.loaded_legacy_cursor_config is True
    assert loaded.agent_command[0] == "agent"


def test_codex_prompt_is_passed_by_stdin_and_autonomous_env_is_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = load_runner()
    config = runner.load_config(TOOL_ROOT / "config/orchestrator.codex.example.json")
    captured: dict[str, Any] = {}

    def fake_run(command: list[str], **kwargs: Any) -> object:
        captured["command"] = command
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(runner.subprocess, "run", fake_run)

    runner.run_agent("implement WP-001", config)

    assert captured["command"][-1] == "-"
    assert captured["input"] == "implement WP-001"
    assert captured["env"]["AGENT_HARNESS_MODE"] == "autonomous"
    assert captured["env"]["AGENT_HARNESS_PROVIDER"] == "codex"


def test_global_gate_parses_machine_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = load_runner()
    config = runner.load_config(TOOL_ROOT / "config/orchestrator.json")

    class Result:
        returncode = 0
        stdout = json.dumps({"status": "passed", "log_path": "/tmp/gate.log"})
        stderr = ""

    monkeypatch.setattr(runner.subprocess, "run", lambda *args, **kwargs: Result())

    result = runner.run_global_gate(config)

    assert result.passed
    assert result.log_path == "/tmp/gate.log"


def test_legacy_config_without_installed_harness_keeps_global_gate_disabled(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    runner = load_runner()
    isolated_repo = tmp_path / "repo"
    isolated_repo.mkdir()
    monkeypatch.setattr(runner, "REPO_ROOT", isolated_repo)
    config = tmp_path / "legacy-no-harness.json"
    config.write_text(
        json.dumps(
            {
                "cursor_command": ["agent", "--print", "--model", "auto"],
                "prompt_template": "config/work-package-prompt.md",
                "verification_shell": ["bash", "-lc"],
            }
        ),
        encoding="utf-8",
    )

    loaded = runner.load_config(config)

    assert loaded.loaded_legacy_cursor_config is True
    assert loaded.global_gate_enabled is False
