from __future__ import annotations

from pathlib import Path
from types import ModuleType

import pytest


def create_git_target(tmp_path: Path) -> Path:
    target = tmp_path / "target"
    target.mkdir()
    (target / ".git").mkdir()
    return target


def decisions_for_existing(
    installer: ModuleType,
    source_root: Path,
    target_root: Path,
    action: object,
) -> dict[Path, object]:
    return {
        relative: action
        for relative in installer.PAYLOAD_PATHS
        if installer.path_lexists(target_root / relative)
        and installer.path_lexists(source_root / relative)
    }


def test_apply_to_empty_repository_copies_complete_payload(
    installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    source_root = installer_module.source_root_from_script()
    target = create_git_target(tmp_path)
    plan = installer_module.create_install_plan(source_root, target, {})

    installer_module.apply_install_plan(plan)

    assert (target / ".tools/work-package-orchestrator/run_work_packages.py").is_file()
    assert (
        target / ".tools/work-package-orchestrator/apply_project_bundle.py"
    ).is_file()
    prompt_dir = target / ".tools/work-package-orchestrator/prompts"
    follow_up = "chatgpt-pro-create-follow-up-work-packages.md"
    assert (prompt_dir / follow_up).is_file()
    assert (target / ".agent-state/reports/.gitkeep").is_file()
    assert (target / "AGENTS.md").is_file()
    assert (target / "import_chatgpt_bundle.py").is_file()
    assert (target / "docs/source/README.md").is_file()
    assert (target / "docs/architecture/decisions.md").is_file()
    assert (target / "docs/architecture/domain-model.md").is_file()
    assert (target / "docs/architecture/target-architecture.md").is_file()
    assert (target / "docs/work-packages/manifest.yaml").is_file()
    assert (target / ".tools/work-package-orchestrator/uv.lock").is_file()


def test_merge_adds_missing_files_and_keeps_existing_content(
    installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    source_root = installer_module.source_root_from_script()
    target = create_git_target(tmp_path)
    config = target / ".tools/work-package-orchestrator/config/orchestrator.json"
    config.parent.mkdir(parents=True)
    config.write_text("target-owned\n", encoding="utf-8")
    marker = target / ".tools/keep-me.txt"
    marker.write_text("keep\n", encoding="utf-8")
    existing_source_map = target / "docs/source/README.md"
    existing_source_map.parent.mkdir(parents=True)
    existing_source_map.write_text("target source map\n", encoding="utf-8")
    existing_architecture = target / "docs/architecture/target-architecture.md"
    existing_architecture.parent.mkdir(parents=True)
    existing_architecture.write_text("target architecture\n", encoding="utf-8")
    existing_wp = target / "docs/work-packages/existing.md"
    existing_wp.parent.mkdir(parents=True)
    existing_wp.write_text("existing\n", encoding="utf-8")
    readme = target / "README.md"
    readme.write_text("target readme\n", encoding="utf-8")

    decisions = decisions_for_existing(
        installer_module,
        source_root,
        target,
        installer_module.ConflictAction.MERGE,
    )
    plan = installer_module.create_install_plan(source_root, target, decisions)
    installer_module.apply_install_plan(plan)

    assert config.read_text(encoding="utf-8") == "target-owned\n"
    assert marker.read_text(encoding="utf-8") == "keep\n"
    assert existing_source_map.read_text(encoding="utf-8") == "target source map\n"
    assert existing_architecture.read_text(encoding="utf-8") == "target architecture\n"
    assert existing_wp.read_text(encoding="utf-8") == "existing\n"
    assert readme.read_text(encoding="utf-8") == "target readme\n"
    assert (target / ".tools/work-package-orchestrator/apply_to_repo.py").is_file()
    assert (target / "docs/architecture/decisions.md").is_file()
    assert (target / "docs/architecture/domain-model.md").is_file()
    assert (target / "docs/work-packages/manifest.yaml").is_file()


def test_overwrite_replaces_only_selected_managed_subtree(
    installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    source_root = installer_module.source_root_from_script()
    target = create_git_target(tmp_path)
    obsolete = target / "docs/work-packages/obsolete.md"
    obsolete.parent.mkdir(parents=True)
    obsolete.write_text("remove\n", encoding="utf-8")
    other_doc = target / "docs/product/keep.md"
    other_doc.parent.mkdir(parents=True)
    other_doc.write_text("preserve\n", encoding="utf-8")

    decisions = {Path("docs/work-packages"): installer_module.ConflictAction.OVERWRITE}
    plan = installer_module.create_install_plan(source_root, target, decisions)
    installer_module.apply_install_plan(plan)

    assert not obsolete.exists()
    assert (target / "docs/work-packages/manifest.yaml").is_file()
    assert other_doc.read_text(encoding="utf-8") == "preserve\n"


def test_overwrite_source_readme_preserves_sibling_source_files(
    installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    source_root = installer_module.source_root_from_script()
    target = create_git_target(tmp_path)
    source_readme = target / "docs/source/README.md"
    source_readme.parent.mkdir(parents=True)
    source_readme.write_text("old source map\n", encoding="utf-8")
    specification = target / "docs/source/specification.md"
    specification.write_text("authoritative specification\n", encoding="utf-8")

    decisions = {
        Path("docs/source/README.md"): installer_module.ConflictAction.OVERWRITE
    }
    plan = installer_module.create_install_plan(source_root, target, decisions)
    installer_module.apply_install_plan(plan)

    assert source_readme.read_text(encoding="utf-8").startswith("# Project Source Map")
    assert specification.read_text(encoding="utf-8") == (
        "authoritative specification\n"
    )


def test_overwrite_architecture_replaces_only_architecture_subtree(
    installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    source_root = installer_module.source_root_from_script()
    target = create_git_target(tmp_path)
    obsolete = target / "docs/architecture/obsolete.md"
    obsolete.parent.mkdir(parents=True)
    obsolete.write_text("remove\n", encoding="utf-8")
    source_map = target / "docs/source/README.md"
    source_map.parent.mkdir(parents=True)
    source_map.write_text("preserve source\n", encoding="utf-8")
    work_package = target / "docs/work-packages/existing.md"
    work_package.parent.mkdir(parents=True)
    work_package.write_text("preserve wp\n", encoding="utf-8")

    decisions = {
        Path("docs/source/README.md"): installer_module.ConflictAction.MERGE,
        Path("docs/architecture"): installer_module.ConflictAction.OVERWRITE,
        Path("docs/work-packages"): installer_module.ConflictAction.MERGE,
    }
    plan = installer_module.create_install_plan(source_root, target, decisions)
    installer_module.apply_install_plan(plan)

    assert not obsolete.exists()
    assert (target / "docs/architecture/target-architecture.md").is_file()
    assert source_map.read_text(encoding="utf-8") == "preserve source\n"
    assert work_package.read_text(encoding="utf-8") == "preserve wp\n"


def test_abort_is_resolved_before_any_write(
    installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    source_root = installer_module.source_root_from_script()
    target = create_git_target(tmp_path)
    existing = target / ".tools"
    existing.mkdir()
    marker = existing / "marker.txt"
    marker.write_text("unchanged\n", encoding="utf-8")

    answers = iter(["a"])
    with pytest.raises(installer_module.UserAbort):
        installer_module.resolve_conflict_actions(
            source_root,
            target,
            policy="ask",
            input_fn=lambda _prompt: next(answers),
        )

    assert marker.read_text(encoding="utf-8") == "unchanged\n"
    assert not (target / "AGENTS.md").exists()


def test_merge_dry_run_lists_additions_and_kept_paths(
    installer_module: ModuleType,
    tmp_path: Path,
    capsys: object,
) -> None:
    source_root = installer_module.source_root_from_script()
    target = create_git_target(tmp_path)
    existing = target / ".tools/work-package-orchestrator/config/orchestrator.json"
    existing.parent.mkdir(parents=True)
    existing.write_text("keep\n", encoding="utf-8")
    decisions = decisions_for_existing(
        installer_module,
        source_root,
        target,
        installer_module.ConflictAction.MERGE,
    )
    plan = installer_module.create_install_plan(source_root, target, decisions)

    installer_module.print_install_plan(plan)
    output = capsys.readouterr().out

    assert "[MERGE] .tools" in output
    assert "ADD FILE" in output
    assert "KEEP" in output
    assert ".tools/work-package-orchestrator/config/orchestrator.json" in output


def test_merge_prompt_explains_non_destructive_behavior(
    installer_module: ModuleType,
    capsys: object,
) -> None:
    action = installer_module.prompt_conflict_action(
        Path(".tools"),
        input_fn=lambda _prompt: "m",
    )
    output = capsys.readouterr().out

    assert action is installer_module.ConflictAction.MERGE
    assert "copy only source paths that do not yet exist" in output
    assert "Existing files and symlinks remain untouched" in output
    assert "exact ADD/KEEP dry run" in output


def test_yes_does_not_bypass_non_git_gate(
    installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    target = tmp_path / "not-git"
    target.mkdir()

    with pytest.raises(installer_module.InstallerError):
        installer_module.ensure_git_target(
            target,
            allow_non_git=False,
            yes=True,
        )


def test_merge_refuses_to_overwrite_file_created_after_dry_run(
    installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    source_root = installer_module.source_root_from_script()
    target = create_git_target(tmp_path)
    (target / ".tools").mkdir()
    decisions = {Path(".tools"): installer_module.ConflictAction.MERGE}
    plan = installer_module.create_install_plan(source_root, target, decisions)
    raced_file = target / ".tools/work-package-orchestrator/apply_to_repo.py"
    raced_file.parent.mkdir(parents=True)
    raced_file.write_text("target-owned\n", encoding="utf-8")

    with pytest.raises(installer_module.InstallerError):
        installer_module.apply_install_plan(plan)

    assert raced_file.read_text(encoding="utf-8") == "target-owned\n"
    assert not (target / "AGENTS.md").exists()


def test_merge_refuses_when_kept_file_disappears_after_dry_run(
    installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    source_root = installer_module.source_root_from_script()
    target = create_git_target(tmp_path)
    kept_file = target / ".tools/work-package-orchestrator/config/orchestrator.json"
    kept_file.parent.mkdir(parents=True)
    kept_file.write_text("target-owned\n", encoding="utf-8")
    decisions = {Path(".tools"): installer_module.ConflictAction.MERGE}
    plan = installer_module.create_install_plan(source_root, target, decisions)
    kept_file.unlink()

    with pytest.raises(installer_module.InstallerError):
        installer_module.apply_install_plan(plan)

    assert not kept_file.exists()
    assert not (target / "AGENTS.md").exists()


def test_installer_rejects_symlinked_parent_for_docs_payload(
    installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    source_root = installer_module.source_root_from_script()
    target = create_git_target(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (target / "docs").symlink_to(outside, target_is_directory=True)

    with pytest.raises(installer_module.InstallerError):
        installer_module.create_install_plan(source_root, target, {})

    assert not (outside / "source").exists()
    assert not (outside / "architecture").exists()
    assert not (outside / "work-packages").exists()


def test_copy_race_rolls_back_prior_payload_without_removing_raced_file(
    installer_module: ModuleType,
    tmp_path: Path,
) -> None:
    source_root = installer_module.source_root_from_script()
    target = create_git_target(tmp_path)
    plan = installer_module.create_install_plan(source_root, target, {})
    raced_readme = target / "README.md"
    raced_readme.write_text("target-owned\n", encoding="utf-8")

    with pytest.raises(installer_module.InstallerError):
        installer_module.apply_install_plan(plan)

    assert raced_readme.read_text(encoding="utf-8") == "target-owned\n"
    assert not (target / ".tools").exists()
    assert not (target / ".agent-state").exists()
    assert not (target / "AGENTS.md").exists()
    assert not (target / "docs").exists()
