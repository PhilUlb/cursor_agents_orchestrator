from __future__ import annotations

import json
import zipfile
from pathlib import Path
from types import ModuleType


def create_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    example = repo / "docs/work-packages/WP-001-example.md"
    example.parent.mkdir(parents=True)
    example.write_text("original example\n", encoding="utf-8")
    agents = repo / "AGENTS.md"
    agents.write_text("original agents\n", encoding="utf-8")
    return repo


def complete_payload() -> dict[str, str]:
    wp = "\n".join(
        [
            "# WP-001: Foundation",
            "",
            "## Metadata",
            "```yaml",
            "id: WP-001",
            "title: Foundation",
            "status: planned",
            "depends_on: []",
            "```",
            "",
            "## Objective",
            "Deliver one bounded project foundation increment.",
            "",
            "## Business and workflow context",
            "This increment establishes the first independently testable boundary.",
            "",
            "## Scope",
            "- Implement the documented foundation behavior.",
            "- Add deterministic tests and preserve stable interfaces.",
            "",
            "## Out of scope",
            "- Later capabilities and unrelated refactoring.",
            "",
            "## Authoritative inputs",
            "Use precise sections from the source map and target architecture.",
            "",
            "## Input contracts",
            "Use canonical repository schemas with explicit validation rules.",
            "",
            "## Output contracts",
            "Preserve ownership, error behavior, and compatibility constraints.",
            "",
            "## Interfaces to implement or modify",
            "Use the project interfaces identified by the target architecture.",
            "",
            "## Behavioral requirements",
            "1. Produce deterministic behavior for documented normal and edge cases.",
            "",
            "## Non-functional requirements",
            "- Preserve security, observability, and portability constraints.",
            "",
            "## Files expected to change",
            "- The bounded application and test files identified by the package.",
            "",
            "## Required tests",
            "Add unit, integration, and contract checks where the boundaries "
            "require them.",
            "",
            "## Verification commands",
            "```bash",
            "python -m pytest -q",
            "```",
            "",
            "## Acceptance criteria",
            "- [ ] All documented behavior and verification gates pass.",
            "",
            "## Definition of Done",
            "The bounded increment is complete, verified, and independently "
            "reviewable.",
            "",
            "## Completion report",
            "Write `.agent-state/reports/WP-001.json` with factual verification "
            "results.",
            "",
            "Project-specific bounded implementation detail. " * 25,
        ]
    )
    return {
        "AGENTS.md": (
            "# Project Agent Rules\n\nUse the documented source hierarchy, preserve "
            "stable interfaces, implement only the current package, and run every "
            "declared verification command. "
            * 4
        ),
        "docs/source/README.md": (
            "# Project Source Map\n\nApproved decisions govern architecture, normative "
            "specifications govern behavior, and tested current behavior governs "
            "compatibility where not superseded. "
            * 4
        ),
        "docs/architecture/decisions.md": (
            "# Architecture Decisions\n\nADR-001 defines the stable dependency "
            "direction, its rationale, consequences, rejected alternatives, and "
            "affected packages. "
            * 4
        ),
        "docs/architecture/domain-model.md": (
            "# Domain Model\n\nCanonical concepts have explicit identities, ownership, "
            "relationships, lifecycle transitions, invariants, and compatibility "
            "rules. "
            * 4
        ),
        "docs/architecture/target-architecture.md": (
            "# Target Architecture\n\nComponents have bounded responsibilities, "
            "explicit interfaces, one dependency direction, state ownership, and "
            "trust boundaries. "
            * 4
        ),
        "docs/work-packages/README.md": (
            "# Project Work Packages\n\nThe manifest orders small independently "
            "testable "
            "increments. Each package carries exact contracts, tests, commands, and a "
            "completion report. "
            * 4
        ),
        "docs/work-packages/manifest.yaml": (
            "version: 1\n"
            "work_packages:\n"
            "  - id: WP-001\n"
            "    title: Foundation\n"
            "    file: docs/work-packages/WP-001-foundation.md\n"
            "    depends_on: []\n"
            "    enabled: true\n"
            "    verification_commands:\n"
            "      - python -m pytest -q\n"
        ),
        "docs/work-packages/WP-001-foundation.md": wp,
    }


def create_bundle(repo: Path, payload: dict[str, str] | None = None) -> Path:
    selected = complete_payload() if payload is None else payload
    manifest = {
        "format_version": 1,
        "bundle_type": "cursor-work-package-project-layer",
        "add_or_replace": list(selected),
        "delete": ["docs/work-packages/WP-001-example.md"],
    }
    bundle = repo / "project_orchestrator_bundle.zip"
    with zipfile.ZipFile(bundle, "w") as archive:
        archive.writestr("_bundle_manifest.json", json.dumps(manifest))
        for relative, content in selected.items():
            archive.writestr(relative, content)
    return bundle


def test_root_import_applies_valid_bundle_and_deletes_zip(
    root_bundle_importer_module: ModuleType,
    bundle_installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    repo = create_repo(tmp_path)
    bundle = create_bundle(repo)

    result = root_bundle_importer_module.main(
        [],
        repo_root=repo,
        engine=bundle_installer_module,
        contract_validator=lambda _root: "validated contracts",
    )

    assert result == 0
    assert not bundle.exists()
    assert (repo / "AGENTS.md").read_text(encoding="utf-8").startswith(
        "# Project Agent Rules"
    )
    assert not (repo / "docs/work-packages/WP-001-example.md").exists()
    assert (repo / "docs/work-packages/WP-001-foundation.md").is_file()
    assert not (
        repo / "project_orchestrator_bundle.validation-errors.txt"
    ).exists()


def test_root_import_dry_run_keeps_zip_and_repository_unchanged(
    root_bundle_importer_module: ModuleType,
    bundle_installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    repo = create_repo(tmp_path)
    bundle = create_bundle(repo)

    result = root_bundle_importer_module.main(
        ["--dry-run"],
        repo_root=repo,
        engine=bundle_installer_module,
        contract_validator=lambda _root: "must not run",
    )

    assert result == 0
    assert bundle.is_file()
    assert (repo / "AGENTS.md").read_text(encoding="utf-8") == "original agents\n"
    assert (repo / "docs/work-packages/WP-001-example.md").is_file()
    assert not (repo / "docs/work-packages/WP-001-foundation.md").exists()


def test_root_import_dry_run_does_not_remove_existing_error_report(
    root_bundle_importer_module: ModuleType,
    bundle_installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    repo = create_repo(tmp_path)
    bundle = create_bundle(repo)
    report = repo / "project_orchestrator_bundle.validation-errors.txt"
    report.write_text("previous deterministic finding\n", encoding="utf-8")

    result = root_bundle_importer_module.main(
        ["--dry-run"],
        repo_root=repo,
        engine=bundle_installer_module,
        contract_validator=lambda _root: "must not run",
    )

    assert result == 0
    assert bundle.is_file()
    assert report.read_text(encoding="utf-8") == "previous deterministic finding\n"


def test_missing_default_bundle_reports_other_root_zip_candidates(
    root_bundle_importer_module: ModuleType,
    bundle_installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    repo = create_repo(tmp_path)
    (repo / "chatgpt-output.zip").write_bytes(b"not relevant")

    result = root_bundle_importer_module.main(
        [],
        repo_root=repo,
        engine=bundle_installer_module,
        contract_validator=lambda _root: "must not run",
    )

    report = repo / "project_orchestrator_bundle.validation-errors.txt"
    assert result == 1
    report_text = report.read_text(encoding="utf-8")
    assert "IMPORT-BUNDLE-001" in report_text
    assert "chatgpt-output.zip" in report_text
    assert "rename the intended root ZIP" in report_text


def test_root_import_reports_invalid_bundle_and_retains_zip(
    root_bundle_importer_module: ModuleType,
    bundle_installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    repo = create_repo(tmp_path)
    bundle = create_bundle(repo, {"AGENTS.md": "# Rules\n" * 20})

    result = root_bundle_importer_module.main(
        [],
        repo_root=repo,
        engine=bundle_installer_module,
        contract_validator=lambda _root: "must not run",
    )

    report = repo / "project_orchestrator_bundle.validation-errors.txt"
    assert result == 1
    assert bundle.is_file()
    assert report.is_file()
    report_text = report.read_text(encoding="utf-8")
    assert "BUNDLE-COMPLETE-001" in report_text
    assert "BUNDLE-COMPLETE-003" in report_text
    assert "No bundle changes were retained" in report_text
    assert (repo / "AGENTS.md").read_text(encoding="utf-8") == "original agents\n"


def test_contract_gate_failure_rolls_back_and_produces_second_pass_report(
    root_bundle_importer_module: ModuleType,
    bundle_installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    repo = create_repo(tmp_path)
    bundle = create_bundle(repo)

    def reject(_root: Path) -> str:
        raise root_bundle_importer_module.ImportWorkflowError(
            root_bundle_importer_module.ImportFailure(
                "IMPORT-CONTRACT-TEST",
                "manifest and Markdown disagree",
                "Make verification commands identical.",
            )
        )

    result = root_bundle_importer_module.main(
        [],
        repo_root=repo,
        engine=bundle_installer_module,
        contract_validator=reject,
    )

    report = repo / "project_orchestrator_bundle.validation-errors.txt"
    assert result == 1
    assert bundle.is_file()
    assert (repo / "AGENTS.md").read_text(encoding="utf-8") == "original agents\n"
    assert (repo / "docs/work-packages/WP-001-example.md").is_file()
    assert not (repo / "docs/work-packages/WP-001-foundation.md").exists()
    assert "IMPORT-CONTRACT-TEST" in report.read_text(encoding="utf-8")


def test_environment_preflight_failure_is_local_and_changes_nothing(
    root_bundle_importer_module: ModuleType,
    bundle_installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    repo = create_repo(tmp_path)
    bundle = create_bundle(repo)

    def reject_environment(_root: Path) -> None:
        raise root_bundle_importer_module.ImportWorkflowError(
            root_bundle_importer_module.ImportFailure(
                "IMPORT-ENV-TEST",
                "PyYAML is missing from the isolated tool environment.",
                "Run uv sync for the namespaced tool.",
                second_pass_applicable=False,
            )
        )

    result = root_bundle_importer_module.main(
        [],
        repo_root=repo,
        engine=bundle_installer_module,
        environment_validator=reject_environment,
        contract_validator=lambda _root: "must not run",
    )

    report = repo / "project_orchestrator_bundle.validation-errors.txt"
    assert result == 1
    assert bundle.is_file()
    assert (repo / "AGENTS.md").read_text(encoding="utf-8") == "original agents\n"
    assert (repo / "docs/work-packages/WP-001-example.md").is_file()
    assert not (repo / "docs/work-packages/WP-001-foundation.md").exists()
    report_text = report.read_text(encoding="utf-8")
    assert "IMPORT-ENV-TEST" in report_text
    assert "Second-pass handoff" in report_text
    assert "Not applicable" in report_text


def test_keep_zip_option_preserves_successful_input_archive(
    root_bundle_importer_module: ModuleType,
    bundle_installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    repo = create_repo(tmp_path)
    bundle = create_bundle(repo)

    result = root_bundle_importer_module.main(
        ["--keep-zip"],
        repo_root=repo,
        engine=bundle_installer_module,
        contract_validator=lambda _root: "validated contracts",
    )

    assert result == 0
    assert bundle.is_file()
    assert (repo / "docs/work-packages/WP-001-foundation.md").is_file()
