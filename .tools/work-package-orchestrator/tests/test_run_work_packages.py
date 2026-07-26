from __future__ import annotations

import json
from pathlib import Path
from types import ModuleType

import pytest


def load_project(orchestrator_module: ModuleType) -> tuple[object, list[object]]:
    config = orchestrator_module.load_config(orchestrator_module.DEFAULT_CONFIG)
    packages = orchestrator_module.load_work_packages(
        orchestrator_module.DEFAULT_MANIFEST
    )
    return config, packages


def test_manifest_and_config_are_valid(orchestrator_module: ModuleType) -> None:
    config, packages = load_project(orchestrator_module)

    assert "auto" in config.cursor_command
    assert config.verification_shell
    assert packages
    assert len({package.identifier for package in packages}) == len(packages)


def test_prompt_targets_exactly_one_package(orchestrator_module: ModuleType) -> None:
    config, packages = load_project(orchestrator_module)
    package = packages[0]

    prompt = orchestrator_module.build_prompt(package, config)

    assert "exactly one repository work package" in prompt
    assert package.identifier in prompt
    assert package.file.name in prompt
    assert f".agent-state/reports/{package.identifier}.json" in prompt


def test_select_packages_rejects_only_and_from_together(
    orchestrator_module: ModuleType,
) -> None:
    _, packages = load_project(orchestrator_module)
    identifier = packages[0].identifier
    with pytest.raises(orchestrator_module.OrchestratorError):
        orchestrator_module.select_packages(
            packages,
            only=identifier,
            from_id=identifier,
        )


def test_independent_verification_captures_output(
    orchestrator_module: ModuleType,
) -> None:
    config, _ = load_project(orchestrator_module)

    result = orchestrator_module.run_verification_command(
        "python -c \"print('verified', end='')\"",
        config,
    )

    assert result.status == "passed"
    assert result.returncode == 0
    assert result.stdout == "verified"


def test_completion_report_requires_all_reported_commands(
    orchestrator_module: ModuleType,
    tmp_path: Path,
) -> None:
    config, packages = load_project(orchestrator_module)
    base_package = packages[0]
    command = "python -c \"print('ok')\""
    package = orchestrator_module.WorkPackage(
        identifier=base_package.identifier,
        title=base_package.title,
        file=base_package.file,
        depends_on=base_package.depends_on,
        enabled=True,
        verification_commands=(command,),
    )
    report_dir = tmp_path / "reports"
    report_dir.mkdir()
    report = {
        "work_package": package.identifier,
        "status": "completed",
        "summary": "done",
        "files_changed": [],
        "interfaces_added_or_changed": [],
        "verification": [
            {
                "command": command,
                "status": "passed",
                "details": "ok",
            }
        ],
        "architecture_decisions": [],
        "deviations": [],
        "remaining_issues": [],
    }
    report_path = report_dir / f"{package.identifier}.json"
    report_path.write_text(json.dumps(report), encoding="utf-8")
    original_reports_dir = orchestrator_module.REPORTS_DIR
    orchestrator_module.REPORTS_DIR = report_dir
    try:
        loaded = orchestrator_module.validate_completion_report(package, config)
    finally:
        orchestrator_module.REPORTS_DIR = original_reports_dir

    assert loaded["status"] == "completed"
