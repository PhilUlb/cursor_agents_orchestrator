from __future__ import annotations

import json
import stat
import zipfile
from pathlib import Path
from types import ModuleType

import pytest


def create_target(tmp_path: Path) -> Path:
    target = tmp_path / "target"
    target.mkdir()
    (target / ".git").mkdir()
    return target


def create_bundle(
    tmp_path: Path,
    *,
    add_or_replace: dict[str, str],
    delete: list[str] | None = None,
    extras: dict[str, str] | None = None,
) -> Path:
    bundle = tmp_path / "project_orchestrator_bundle.zip"
    manifest = {
        "format_version": 1,
        "bundle_type": "cursor-work-package-project-layer",
        "add_or_replace": list(add_or_replace),
        "delete": delete or [],
    }
    with zipfile.ZipFile(bundle, "w") as archive:
        archive.writestr("_bundle_manifest.json", json.dumps(manifest))
        for name, content in add_or_replace.items():
            archive.writestr(name, content)
        for name, content in (extras or {}).items():
            archive.writestr(name, content)
    return bundle


def test_valid_bundle_replaces_adds_and_deletes_allowed_files(
    bundle_installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    target = create_target(tmp_path)
    agents = target / "AGENTS.md"
    agents.write_text("old rules\n", encoding="utf-8")
    architecture = target / "docs/architecture/target-architecture.md"
    architecture.parent.mkdir(parents=True)
    architecture.write_text("old architecture\n", encoding="utf-8")
    example = target / "docs/work-packages/WP-001-example.md"
    example.parent.mkdir(parents=True)
    example.write_text("old example\n", encoding="utf-8")
    bundle = create_bundle(
        tmp_path,
        add_or_replace={
            "AGENTS.md": "project rules\n",
            "docs/source/README.md": "# Project sources\n",
            "docs/architecture/decisions.md": "# Decisions\n",
            "docs/architecture/target-architecture.md": "# Target\n",
            "docs/work-packages/WP-001-foundation.md": "# Foundation\n",
        },
        delete=["docs/work-packages/WP-001-example.md"],
    )

    result = bundle_installer_module.main(
        [str(bundle), "--target", str(target), "--yes"]
    )

    assert result == 0
    assert agents.read_text(encoding="utf-8") == "project rules\n"
    assert (target / "docs/source/README.md").read_text(
        encoding="utf-8"
    ) == "# Project sources\n"
    assert (target / "docs/architecture/decisions.md").read_text(
        encoding="utf-8"
    ) == "# Decisions\n"
    assert architecture.read_text(encoding="utf-8") == "# Target\n"
    assert not example.exists()
    assert (
        target / "docs/work-packages/WP-001-foundation.md"
    ).read_text(encoding="utf-8") == "# Foundation\n"


def test_bundle_dry_run_changes_nothing(
    bundle_installer_module: ModuleType,
    tmp_path: Path,
    capsys: object,
) -> None:
    target = create_target(tmp_path)
    agents = target / "AGENTS.md"
    agents.write_text("old\n", encoding="utf-8")
    bundle = create_bundle(
        tmp_path,
        add_or_replace={"AGENTS.md": "new\n"},
    )

    result = bundle_installer_module.main(
        [str(bundle), "--target", str(target), "--dry-run"]
    )
    output = capsys.readouterr().out

    assert result == 0
    assert "REPLACE" in output
    assert "AGENTS.md" in output
    assert agents.read_text(encoding="utf-8") == "old\n"


def test_bundle_reports_nested_manifest_as_wrapper_directory_error(
    bundle_installer_module: ModuleType,
    tmp_path: Path,
    capsys: object,
) -> None:
    target = create_target(tmp_path)
    bundle = tmp_path / "project_orchestrator_bundle.zip"
    with zipfile.ZipFile(bundle, "w") as archive:
        archive.writestr(
            "project_orchestrator_bundle/_bundle_manifest.json",
            json.dumps(
                {
                    "format_version": 1,
                    "bundle_type": "cursor-work-package-project-layer",
                    "add_or_replace": [],
                    "delete": [],
                }
            ),
        )

    result = bundle_installer_module.main(
        [str(bundle), "--target", str(target), "--dry-run"]
    )
    captured = capsys.readouterr()

    assert result == 1
    assert "nested instead of being at ZIP root" in captured.err
    assert "wrapper directory" in captured.err


def test_bundle_rejects_disallowed_application_path(
    bundle_installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    target = create_target(tmp_path)
    bundle = create_bundle(
        tmp_path,
        add_or_replace={"src/application.py": "print('no')\n"},
    )

    result = bundle_installer_module.main(
        [str(bundle), "--target", str(target), "--yes"]
    )

    assert result == 1
    assert not (target / "src/application.py").exists()


@pytest.mark.parametrize(
    "path",
    [
        "docs/architecture/nested/component.md",
        "docs/architecture/diagram.mmd",
        "docs/source/specification.md",
    ],
)
def test_bundle_rejects_paths_outside_planning_allowlist(
    bundle_installer_module: ModuleType,
    tmp_path: Path,
    path: str,
) -> None:
    target = create_target(tmp_path)
    bundle = create_bundle(
        tmp_path,
        add_or_replace={path: "not allowed\n"},
    )

    result = bundle_installer_module.main(
        [str(bundle), "--target", str(target), "--yes"]
    )

    assert result == 1
    assert not (target / path).exists()


def test_bundle_rejects_architecture_delete(
    bundle_installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    target = create_target(tmp_path)
    architecture = target / "docs/architecture/decisions.md"
    architecture.parent.mkdir(parents=True)
    architecture.write_text("keep\n", encoding="utf-8")
    bundle = create_bundle(
        tmp_path,
        add_or_replace={},
        delete=["docs/architecture/decisions.md"],
    )

    result = bundle_installer_module.main(
        [str(bundle), "--target", str(target), "--yes"]
    )

    assert result == 1
    assert architecture.read_text(encoding="utf-8") == "keep\n"


def test_bundle_rejects_unlisted_extra_file(
    bundle_installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    target = create_target(tmp_path)
    bundle = create_bundle(
        tmp_path,
        add_or_replace={"AGENTS.md": "rules\n"},
        extras={"docs/work-packages/unlisted.md": "unexpected\n"},
    )

    result = bundle_installer_module.main(
        [str(bundle), "--target", str(target), "--yes"]
    )

    assert result == 1
    assert not (target / "AGENTS.md").exists()


def test_bundle_rejects_path_traversal(
    bundle_installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    target = create_target(tmp_path)
    bundle = create_bundle(
        tmp_path,
        add_or_replace={"../AGENTS.md": "escape\n"},
    )

    result = bundle_installer_module.main(
        [str(bundle), "--target", str(target), "--yes"]
    )

    assert result == 1
    assert not (tmp_path / "AGENTS.md").exists()


def test_bundle_rejects_symbolic_link_entry(
    bundle_installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    target = create_target(tmp_path)
    bundle = tmp_path / "project_orchestrator_bundle.zip"
    path = "docs/work-packages/WP-001-link.md"
    manifest = {
        "format_version": 1,
        "bundle_type": "cursor-work-package-project-layer",
        "add_or_replace": [path],
        "delete": [],
    }
    link_info = zipfile.ZipInfo(path)
    link_info.create_system = 3
    link_info.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(bundle, "w") as archive:
        archive.writestr("_bundle_manifest.json", json.dumps(manifest))
        archive.writestr(link_info, "../../outside")

    result = bundle_installer_module.main(
        [str(bundle), "--target", str(target), "--yes"]
    )

    assert result == 1
    assert not (target / path).exists()


def test_bundle_refuses_target_created_after_dry_run(
    bundle_installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    target = create_target(tmp_path)
    bundle = create_bundle(
        tmp_path,
        add_or_replace={"AGENTS.md": "bundle rules\n"},
    )

    with zipfile.ZipFile(bundle) as archive:
        manifest = bundle_installer_module.load_bundle_manifest(archive)
        files = bundle_installer_module.validate_archive_entries(archive, manifest)
        plan = bundle_installer_module.create_plan(bundle, target, manifest)
        raced = target / "AGENTS.md"
        raced.write_text("target-owned\n", encoding="utf-8")

        with pytest.raises(bundle_installer_module.BundleError):
            bundle_installer_module.apply_plan(plan, archive, files)

    assert raced.read_text(encoding="utf-8") == "target-owned\n"


def test_bundle_refuses_existing_file_changed_after_dry_run(
    bundle_installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    target = create_target(tmp_path)
    agents = target / "AGENTS.md"
    agents.write_text("original\n", encoding="utf-8")
    bundle = create_bundle(
        tmp_path,
        add_or_replace={"AGENTS.md": "bundle rules\n"},
    )

    with zipfile.ZipFile(bundle) as archive:
        manifest = bundle_installer_module.load_bundle_manifest(archive)
        files = bundle_installer_module.validate_archive_entries(archive, manifest)
        plan = bundle_installer_module.create_plan(bundle, target, manifest)
        agents.write_text("concurrent change\n", encoding="utf-8")

        with pytest.raises(bundle_installer_module.BundleError):
            bundle_installer_module.apply_plan(plan, archive, files)

    assert agents.read_text(encoding="utf-8") == "concurrent change\n"


def test_bundle_refuses_delete_missing_path_created_after_dry_run(
    bundle_installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    target = create_target(tmp_path)
    relative = "docs/work-packages/WP-099-obsolete.md"
    bundle = create_bundle(
        tmp_path,
        add_or_replace={},
        delete=[relative],
    )

    with zipfile.ZipFile(bundle) as archive:
        manifest = bundle_installer_module.load_bundle_manifest(archive)
        files = bundle_installer_module.validate_archive_entries(archive, manifest)
        plan = bundle_installer_module.create_plan(bundle, target, manifest)
        raced = target / relative
        raced.parent.mkdir(parents=True)
        raced.write_text("target-owned\n", encoding="utf-8")

        with pytest.raises(bundle_installer_module.BundleError):
            bundle_installer_module.apply_plan(plan, archive, files)

    assert raced.read_text(encoding="utf-8") == "target-owned\n"


def complete_payload() -> dict[str, str]:
    wp_body = "\n".join(
        [
            "# WP-001: Project foundation",
            "",
            "## Metadata",
            "```yaml",
            "id: WP-001",
            "title: Project foundation",
            "status: planned",
            "depends_on: []",
            "```",
            "",
            "## Objective",
            "Establish one bounded, testable project foundation increment.",
            "",
            "## Scope",
            "- Implement the explicitly documented foundation behavior.",
            "- Add deterministic tests for all changed behavior.",
            "",
            "## Out of scope",
            "- Any later capability or unrelated refactoring.",
            "",
            "## Authoritative inputs",
            "Use the project source map and target architecture sections cited here.",
            "",
            "## Input contracts",
            "Inputs use the canonical repository contracts without hidden context.",
            "",
            "## Output contracts",
            "Outputs preserve stable interfaces and documented ownership.",
            "",
            "## Required tests",
            "Add unit and contract tests for the bounded increment.",
            "",
            "## Verification commands",
            "```bash",
            "python -m pytest -q",
            "```",
            "",
            "## Acceptance criteria",
            "- [ ] The bounded behavior and tests are complete.",
            "",
            "## Completion report",
            "Write `.agent-state/reports/WP-001.json` with factual results.",
            "",
            "Additional project-specific detail " * 20,
        ]
    )
    return {
        "AGENTS.md": (
            "# Project Agent Rules\n\nFollow the repository source hierarchy, "
            "preserve stable interfaces, run all declared checks, and never implement "
            "future packages prematurely. " * 3
        ),
        "docs/source/README.md": (
            "# Project Source Map\n\nThe approved specification governs product "
            "behavior, tested repository behavior governs compatibility, and explicit "
            "decision records govern architecture. " * 3
        ),
        "docs/architecture/decisions.md": (
            "# Architecture Decisions\n\nADR-001 establishes the stable dependency "
            "direction and records its rationale, consequences, and source references. "
            * 3
        ),
        "docs/architecture/domain-model.md": (
            "# Domain Model\n\nThe canonical project entity has explicit identity, "
            "ownership, lifecycle, invariants, persistence, and compatibility rules. "
            * 3
        ),
        "docs/architecture/target-architecture.md": (
            "# Target Architecture\n\nComponents expose explicit interfaces, own their "
            "state, follow one dependency direction, and preserve trust boundaries. "
            * 3
        ),
        "docs/work-packages/README.md": (
            "# Project Work Packages\n\nPackages are ordered by the manifest, "
            "bounded to one testable increment, and independently verified before "
            "later work starts. "
            * 3
        ),
        "docs/work-packages/manifest.yaml": (
            "version: 1\nwork_packages:\n"
            "  - id: WP-001\n"
            "    title: Project foundation\n"
            "    file: docs/work-packages/WP-001-project-foundation.md\n"
            "    depends_on: []\n"
            "    enabled: true\n"
            "    verification_commands:\n"
            "      - python -m pytest -q\n"
        ),
        "docs/work-packages/WP-001-project-foundation.md": wp_body,
    }


def test_complete_bundle_contract_accepts_full_project_layer(
    bundle_installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    target = create_target(tmp_path)
    example = target / "docs/work-packages/WP-001-example.md"
    example.parent.mkdir(parents=True)
    example.write_text("placeholder\n", encoding="utf-8")
    bundle = create_bundle(
        tmp_path,
        add_or_replace=complete_payload(),
        delete=["docs/work-packages/WP-001-example.md"],
    )

    with zipfile.ZipFile(bundle) as archive:
        manifest = bundle_installer_module.load_bundle_manifest(archive)
        files = bundle_installer_module.validate_archive_entries(archive, manifest)
        issues = bundle_installer_module.validate_complete_bundle(
            archive,
            manifest,
            files,
            target,
        )

    assert issues == ()


def test_complete_bundle_contract_reports_missing_required_and_real_wp(
    bundle_installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    target = create_target(tmp_path)
    bundle = create_bundle(
        tmp_path,
        add_or_replace={"AGENTS.md": "# Project rules\n" * 20},
    )

    with zipfile.ZipFile(bundle) as archive:
        manifest = bundle_installer_module.load_bundle_manifest(archive)
        files = bundle_installer_module.validate_archive_entries(archive, manifest)
        issues = bundle_installer_module.validate_complete_bundle(
            archive,
            manifest,
            files,
            target,
        )

    codes = {issue.code for issue in issues}
    assert "BUNDLE-COMPLETE-001" in codes
    assert "BUNDLE-COMPLETE-003" in codes


def test_complete_bundle_requires_superseded_existing_wp_to_be_deleted(
    bundle_installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    target = create_target(tmp_path)
    old_wp = target / "docs/work-packages/WP-099-old.md"
    old_wp.parent.mkdir(parents=True)
    old_wp.write_text("old\n", encoding="utf-8")
    bundle = create_bundle(tmp_path, add_or_replace=complete_payload())

    with zipfile.ZipFile(bundle) as archive:
        manifest = bundle_installer_module.load_bundle_manifest(archive)
        files = bundle_installer_module.validate_archive_entries(archive, manifest)
        issues = bundle_installer_module.validate_complete_bundle(
            archive,
            manifest,
            files,
            target,
        )

    assert any(issue.code == "BUNDLE-COMPLETE-005" for issue in issues)
    assert any("WP-099-old.md" in issue.message for issue in issues)


def test_post_apply_validation_failure_rolls_back_every_bundle_change(
    bundle_installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    target = create_target(tmp_path)
    agents = target / "AGENTS.md"
    agents.write_text("old rules\n", encoding="utf-8")
    example = target / "docs/work-packages/WP-001-example.md"
    example.parent.mkdir(parents=True)
    example.write_text("old example\n", encoding="utf-8")
    bundle = create_bundle(
        tmp_path,
        add_or_replace={"AGENTS.md": "new rules\n"},
        delete=["docs/work-packages/WP-001-example.md"],
    )

    with zipfile.ZipFile(bundle) as archive:
        manifest = bundle_installer_module.load_bundle_manifest(archive)
        files = bundle_installer_module.validate_archive_entries(archive, manifest)
        plan = bundle_installer_module.create_plan(bundle, target, manifest)

        def reject() -> None:
            raise bundle_installer_module.BundleError("contract mismatch")

        with pytest.raises(
            bundle_installer_module.BundleError,
            match="contract mismatch",
        ):
            bundle_installer_module.apply_plan(
                plan,
                archive,
                files,
                post_apply_validation=reject,
            )

    assert agents.read_text(encoding="utf-8") == "old rules\n"
    assert example.read_text(encoding="utf-8") == "old example\n"
