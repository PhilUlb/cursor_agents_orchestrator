"""Eight-way workflow matrix: platform x repo kind x initial/follow-up.

Exercises real installer, importers, and --validate-only without model subprocesses.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import zipfile
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
COMPONENTS = frozenset({"harness", "orchestrator"})
INITIAL_PROMPT = "chatgpt-pro-create-agent-work-packages.md"
FOLLOW_UP_PROMPT = "chatgpt-pro-create-follow-up-work-packages.md"
NEUTRAL_BUNDLE_TYPE = "work-package-project-layer"
LEGACY_BUNDLE_TYPE = "cursor-work-package-project-layer"
VERIFY_CMD = "python -m pytest -q"


def load_module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def load_installer() -> ModuleType:
    return load_module(
        f"workflow_matrix_installer_{id(object())}",
        REPO_ROOT / "install_agent_tooling.py",
    )


def load_agent_importer() -> ModuleType:
    return load_module(
        f"workflow_matrix_agent_importer_{id(object())}",
        REPO_ROOT / "import_agent_bundle.py",
    )


def load_legacy_importer() -> ModuleType:
    return load_module(
        f"workflow_matrix_legacy_importer_{id(object())}",
        REPO_ROOT / "import_chatgpt_bundle.py",
    )


def load_target_runner(target: Path) -> ModuleType:
    path = target / ".tools/work-package-orchestrator/run_work_packages.py"
    return load_module(f"workflow_matrix_runner_{target.name}_{id(target)}", path)


def wp_markdown(
    *,
    identifier: str,
    title: str,
    depends_on: list[str] | None = None,
) -> str:
    deps = depends_on or []
    deps_yaml = "[]" if not deps else json.dumps(deps)
    return "\n".join(
        [
            f"# {identifier}: {title}",
            "",
            "## Metadata",
            "```yaml",
            f"id: {identifier}",
            f"title: {title}",
            "status: planned",
            f"depends_on: {deps_yaml}",
            "```",
            "",
            "## Objective",
            f"Deliver the bounded {title} increment with deterministic verification.",
            "",
            "## Business and workflow context",
            "This package advances one independently testable planning boundary.",
            "",
            "## Scope",
            "- Implement only the documented behavior for this package.",
            "- Preserve stable interfaces and add required tests.",
            "",
            "## Out of scope",
            "- Later packages, unrelated refactors, and provider migrations.",
            "",
            "## Authoritative inputs",
            "Use the project source map and architecture decisions cited here.",
            "",
            "## Input contracts",
            "Inputs follow repository schemas with explicit validation.",
            "",
            "## Output contracts",
            "Outputs preserve ownership, errors, and compatibility rules.",
            "",
            "## Interfaces to implement or modify",
            "Use the interfaces identified by the target architecture.",
            "",
            "## Behavioral requirements",
            "1. Produce deterministic behavior for documented cases.",
            "",
            "## Non-functional requirements",
            "- Preserve security, observability, and portability constraints.",
            "",
            "## Files expected to change",
            "- The bounded application and test files for this package.",
            "",
            "## Required tests",
            "Add unit and contract checks where boundaries require them.",
            "",
            "## Verification commands",
            "```bash",
            VERIFY_CMD,
            "```",
            "",
            "## Acceptance criteria",
            "- [ ] Documented behavior and verification gates pass.",
            "",
            "## Definition of Done",
            "The bounded increment is complete, verified, and reviewable.",
            "",
            "## Completion report",
            f"Write `.agent-state/reports/{identifier}.json` with factual results.",
            "",
            "Project-specific bounded implementation detail. " * 25,
        ]
    )


def initial_planning_payload() -> dict[str, str]:
    return {
        "AGENTS.md": (
            "# Project Agent Rules\n\nUse the documented source hierarchy, preserve "
            "stable interfaces, implement only the current package, and run every "
            "declared verification command. " * 4
        ),
        "docs/source/README.md": (
            "# Project Source Map\n\nApproved decisions govern architecture, normative "
            "specifications govern behavior, and tested current behavior governs "
            "compatibility where not superseded. " * 4
        ),
        "docs/architecture/decisions.md": (
            "# Architecture Decisions\n\nADR-001 defines the stable dependency "
            "direction, its rationale, consequences, rejected alternatives, and "
            "affected packages. " * 4
        ),
        "docs/architecture/domain-model.md": (
            "# Domain Model\n\nCanonical concepts have explicit identities, ownership, "
            "relationships, lifecycle transitions, invariants, and compatibility "
            "rules. " * 4
        ),
        "docs/architecture/target-architecture.md": (
            "# Target Architecture\n\nComponents have bounded responsibilities, "
            "explicit interfaces, one dependency direction, state ownership, and "
            "trust boundaries. " * 4
        ),
        "docs/work-packages/README.md": (
            "# Project Work Packages\n\nThe manifest orders small independently "
            "testable increments. Each package carries exact contracts, tests, "
            "commands, and a completion report. " * 4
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
            f"      - {VERIFY_CMD}\n"
        ),
        "docs/work-packages/WP-001-foundation.md": wp_markdown(
            identifier="WP-001",
            title="Foundation",
        ),
    }


def write_initial_bundle(
    target: Path,
    *,
    bundle_type: str = NEUTRAL_BUNDLE_TYPE,
    delete: list[str] | None = None,
) -> Path:
    payload = initial_planning_payload()
    delete_paths = delete or ["docs/work-packages/WP-001-example.md"]
    bundle = target / "project_orchestrator_bundle.zip"
    with zipfile.ZipFile(bundle, "w") as archive:
        archive.writestr(
            "_bundle_manifest.json",
            json.dumps(
                {
                    "format_version": 1,
                    "bundle_type": bundle_type,
                    "add_or_replace": list(payload),
                    "delete": delete_paths,
                }
            ),
        )
        for relative, content in payload.items():
            archive.writestr(relative, content)
    return bundle


def follow_up_overlay_files(historical_manifest: str) -> dict[str, str]:
    """Build an append-only follow-up overlay (manifest + new WP only)."""
    assert "WP-001" in historical_manifest
    assert "WP-002" not in historical_manifest
    new_entry = (
        "  - id: WP-002\n"
        "    title: Follow-up increment\n"
        "    file: docs/work-packages/WP-002-follow-up.md\n"
        "    depends_on:\n"
        "      - WP-001\n"
        "    enabled: true\n"
        "    verification_commands:\n"
        f"      - {VERIFY_CMD}\n"
    )
    updated = historical_manifest.rstrip() + "\n" + new_entry
    return {
        "docs/work-packages/manifest.yaml": updated,
        "docs/work-packages/WP-002-follow-up.md": wp_markdown(
            identifier="WP-002",
            title="Follow-up increment",
            depends_on=["WP-001"],
        ),
    }


def apply_follow_up_overlay_manually(target: Path, files: dict[str, str]) -> None:
    """Apply follow-up by direct extract — never via a complete-bundle importer."""
    for relative, content in files.items():
        path = target / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def install_tooling(
    installer: ModuleType,
    target: Path,
    *,
    platform: str,
    profile: str = "generic",
    on_conflict: str = "merge",
) -> None:
    roots = installer.copy_roots_for(REPO_ROOT, COMPONENTS)
    decisions = installer.choose_actions(roots, target, on_conflict)
    installer.apply_installation(
        source_root=REPO_ROOT,
        target_root=target,
        roots=roots,
        decisions=decisions,
        platform=platform,
        components=COMPONENTS,
        profile=profile,
        repair_rounds=1,
    )


def make_existing_repo(tmp_path: Path, *, platform: str) -> Path:
    target = tmp_path / f"existing-{platform}"
    target.mkdir()
    (target / ".git").mkdir()
    (target / "src").mkdir()
    (target / "src/app.py").write_text("print('foreign')\n", encoding="utf-8")
    (target / "AGENTS.md").write_text(
        "# Foreign project agents\n\nKeep this outside managed blocks.\n",
        encoding="utf-8",
    )
    (target / ".gitignore").write_text("foreign.pyc\n", encoding="utf-8")
    (target / ".agent-state/reports").mkdir(parents=True)
    (target / ".agent-state/status.json").write_text(
        '{"sentinel":"state-before-install"}\n', encoding="utf-8"
    )
    (target / ".agent-state/reports/WP-001.json").write_text(
        '{"sentinel":"report-before-install"}\n', encoding="utf-8"
    )
    for relative, content in (
        ("docs/source/README.md", "SENTINEL::source\n"),
        ("docs/architecture/decisions.md", "SENTINEL::decisions\n"),
        ("docs/work-packages/manifest.yaml", "SENTINEL::manifest\n"),
        ("docs/work-packages/WP-001-historical.md", "SENTINEL::historical\n"),
    ):
        path = target / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    if platform == "cursor":
        cursor = target / ".cursor"
        cursor.mkdir()
        (cursor / "hooks.json").write_text(
            json.dumps(
                {
                    "version": 1,
                    "hooks": {
                        "stop": [{"command": "./foreign-cursor.sh"}],
                    },
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    else:
        codex = target / ".codex"
        codex.mkdir()
        (codex / "hooks.json").write_text(
            json.dumps(
                {
                    "description": "foreign codex hooks",
                    "hooks": {
                        "SessionStart": [
                            {
                                "hooks": [
                                    {
                                        "type": "command",
                                        "command": "./foreign-codex.sh",
                                    }
                                ]
                            }
                        ]
                    },
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    return target


def make_fresh_repo(tmp_path: Path, *, platform: str) -> Path:
    target = tmp_path / f"fresh-{platform}"
    target.mkdir()
    (target / ".git").mkdir()
    return target


def assert_platform_roots(target: Path, platform: str) -> None:
    if platform == "cursor":
        assert (target / ".cursor/hooks.json").is_file()
        assert not (target / ".codex").exists()
        hooks = json.loads((target / ".cursor/hooks.json").read_text(encoding="utf-8"))
        assert hooks["version"] == 1
    else:
        assert (target / ".codex/hooks.json").is_file()
        assert not (target / ".cursor").exists()
        hooks = json.loads((target / ".codex/hooks.json").read_text(encoding="utf-8"))
        assert "version" not in hooks


def assert_provider(target: Path, platform: str) -> None:
    config = json.loads(
        (
            target / ".tools/work-package-orchestrator/config/orchestrator.json"
        ).read_text(encoding="utf-8")
    )
    assert config["agent"]["provider"] == platform


def assert_tooling_skeleton(target: Path) -> None:
    assert (target / ".tools/agent-harness/harness.py").is_file()
    assert (target / ".tools/work-package-orchestrator/run_work_packages.py").is_file()
    assert (target / ".agent-state").is_dir()
    assert (target / "docs/work-packages").is_dir()
    assert (target / "docs/source").is_dir()
    assert (target / "docs/architecture").is_dir()
    assert (target / "import_agent_bundle.py").is_file()
    assert (target / "import_chatgpt_bundle.py").is_file()
    prompts = target / ".tools/work-package-orchestrator/prompts"
    assert (prompts / INITIAL_PROMPT).is_file()
    assert (prompts / FOLLOW_UP_PROMPT).is_file()


def assert_no_provider_specific_follow_up_prompt(target: Path) -> None:
    prompts = target / ".tools/work-package-orchestrator/prompts"
    names = {path.name for path in prompts.glob("*.md")}
    assert FOLLOW_UP_PROMPT in names
    assert not any("cursor" in name and "follow" in name for name in names)
    assert not any("codex" in name and "follow" in name for name in names)


def run_validate_only(target: Path) -> str:
    runner = load_target_runner(target)
    config_path = target / ".tools/work-package-orchestrator/config/orchestrator.json"
    manifest_path = target / "docs/work-packages/manifest.yaml"
    exit_code = runner.main(
        [
            "--validate-only",
            "--config",
            str(config_path),
            "--manifest",
            str(manifest_path),
        ]
    )
    assert exit_code == 0
    config = runner.load_config(config_path)
    packages = runner.load_work_packages(manifest_path)
    return f"{config.provider}:{len(packages)}"


def import_neutral_initial_bundle(target: Path) -> None:
    agent_importer = load_agent_importer()
    legacy = agent_importer.patch_legacy_workflow(load_legacy_importer())

    def contract_validator(repo_root: Path) -> str:
        return run_validate_only(repo_root)

    result = legacy.main(
        [],
        repo_root=target,
        contract_validator=contract_validator,
        environment_validator=lambda _root: None,
    )
    assert result == 0
    assert not (target / "project_orchestrator_bundle.zip").exists()


def provision_initial(
    installer: ModuleType,
    tmp_path: Path,
    *,
    platform: str,
    repo_kind: str,
) -> Path:
    if repo_kind == "existing":
        target = make_existing_repo(tmp_path, platform=platform)
        foreign_app = (target / "src/app.py").read_bytes()
        state_before = (target / ".agent-state/status.json").read_bytes()
        historical_wp = (
            target / "docs/work-packages/WP-001-historical.md"
        ).read_bytes()
        agents_prefix = "# Foreign project agents"
        install_tooling(installer, target, platform=platform)
        assert (target / "src/app.py").read_bytes() == foreign_app
        assert (target / ".agent-state/status.json").read_bytes() == state_before
        assert (
            target / "docs/work-packages/WP-001-historical.md"
        ).read_bytes() == historical_wp
        assert (
            (target / "AGENTS.md").read_text(encoding="utf-8").startswith(agents_prefix)
        )
        if platform == "cursor":
            hooks = json.loads(
                (target / ".cursor/hooks.json").read_text(encoding="utf-8")
            )
            assert {"command": "./foreign-cursor.sh"} in hooks["hooks"]["stop"]
        else:
            hooks = json.loads(
                (target / ".codex/hooks.json").read_text(encoding="utf-8")
            )
            assert "SessionStart" in hooks["hooks"]
            assert hooks["hooks"]["SessionStart"][0]["hooks"][0]["command"] == (
                "./foreign-codex.sh"
            )
    else:
        target = make_fresh_repo(tmp_path, platform=platform)
        install_tooling(installer, target, platform=platform)

    assert_platform_roots(target, platform)
    assert_tooling_skeleton(target)
    assert_provider(target, platform)
    delete = ["docs/work-packages/WP-001-example.md"]
    historical = target / "docs/work-packages/WP-001-historical.md"
    if historical.is_file():
        delete.append("docs/work-packages/WP-001-historical.md")
    write_initial_bundle(target, bundle_type=NEUTRAL_BUNDLE_TYPE, delete=delete)
    import_neutral_initial_bundle(target)
    assert (target / "docs/work-packages/WP-001-foundation.md").is_file()
    assert not (target / "docs/work-packages/WP-001-example.md").exists()
    assert not historical.exists()
    summary = run_validate_only(target)
    assert summary.startswith(f"{platform}:")
    return target


@pytest.mark.parametrize("platform", ["cursor", "codex"])
@pytest.mark.parametrize("repo_kind", ["existing", "fresh"])
def test_matrix_initial_flow(
    tmp_path: Path,
    platform: str,
    repo_kind: str,
) -> None:
    installer = load_installer()
    target = provision_initial(
        installer,
        tmp_path,
        platform=platform,
        repo_kind=repo_kind,
    )
    assert_no_provider_specific_follow_up_prompt(target)


def test_matrix_codex_fresh_rejects_non_git_even_with_allow_non_git(
    tmp_path: Path,
) -> None:
    installer = load_installer()
    target = tmp_path / "non-git-codex"
    target.mkdir()
    marker = target / "untouched.txt"
    marker.write_text("keep\n", encoding="utf-8")
    before = sorted(path.name for path in target.iterdir())

    with pytest.raises(
        installer.InstallerError,
        match=r"git init.*Codex Exec.*hooks require Git",
    ):
        installer.validate_environment(
            source_root=REPO_ROOT,
            target_root=target,
            components=COMPONENTS,
            platform="codex",
            repair_rounds=1,
            allow_non_git=True,
            configure_python=False,
            profile="generic",
        )

    assert marker.read_text(encoding="utf-8") == "keep\n"
    assert sorted(path.name for path in target.iterdir()) == before
    assert not (target / ".tools").exists()
    assert not (target / ".codex").exists()


@pytest.mark.parametrize("platform", ["cursor", "codex"])
@pytest.mark.parametrize("repo_kind", ["existing", "fresh"])
def test_matrix_follow_up_flow(
    tmp_path: Path,
    platform: str,
    repo_kind: str,
) -> None:
    installer = load_installer()
    target = provision_initial(
        installer,
        tmp_path,
        platform=platform,
        repo_kind=repo_kind,
    )

    historical_wp = target / "docs/work-packages/WP-001-foundation.md"
    historical_bytes = historical_wp.read_bytes()
    historical_manifest = (target / "docs/work-packages/manifest.yaml").read_text(
        encoding="utf-8"
    )
    state_path = target / ".agent-state/status.json"
    report_path = target / ".agent-state/reports/WP-001.json"
    state_path.write_text('{"sentinel":"post-initial-state"}\n', encoding="utf-8")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text('{"sentinel":"post-initial-report"}\n', encoding="utf-8")
    state_before = state_path.read_bytes()
    report_before = report_path.read_bytes()

    overlay = follow_up_overlay_files(historical_manifest)
    assert set(overlay) == {
        "docs/work-packages/manifest.yaml",
        "docs/work-packages/WP-002-follow-up.md",
    }
    apply_follow_up_overlay_manually(target, overlay)

    assert historical_wp.read_bytes() == historical_bytes
    assert state_path.read_bytes() == state_before
    assert report_path.read_bytes() == report_before
    updated_manifest = (target / "docs/work-packages/manifest.yaml").read_text(
        encoding="utf-8"
    )
    assert updated_manifest.startswith(historical_manifest.rstrip())
    assert "id: WP-002" in updated_manifest
    assert updated_manifest.index("id: WP-001") < updated_manifest.index("id: WP-002")
    assert_provider(target, platform)
    assert_no_provider_specific_follow_up_prompt(target)
    summary = run_validate_only(target)
    assert summary == f"{platform}:2"


def test_matrix_legacy_importer_still_accepts_legacy_bundle_type(
    tmp_path: Path,
) -> None:
    installer = load_installer()
    target = make_fresh_repo(tmp_path, platform="cursor")
    install_tooling(installer, target, platform="cursor")
    write_initial_bundle(target, bundle_type=LEGACY_BUNDLE_TYPE)
    legacy = load_legacy_importer()

    result = legacy.main(
        [],
        repo_root=target,
        contract_validator=run_validate_only,
        environment_validator=lambda _root: None,
    )

    assert result == 0
    assert (target / "docs/work-packages/WP-001-foundation.md").is_file()


def test_matrix_preferred_initial_flow_documents_neutral_importer() -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    preferred, _, legacy = readme.partition("## Legacy Cursor importer compatibility")
    assert "work-package-project-layer" in preferred
    assert "python3 import_agent_bundle.py" in preferred
    assert "python3 import_chatgpt_bundle.py" not in preferred
    assert "import_chatgpt_bundle.py" in legacy
    assert "cursor-work-package-project-layer" in legacy
    namespaced = (REPO_ROOT / ".tools/work-package-orchestrator/README.md").read_bytes()
    assert namespaced == (REPO_ROOT / "README.md").read_bytes()


def test_matrix_autonomous_rules_forbid_git_mutations() -> None:
    agents = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert "Git is strictly read-only" in agents or "Never stage, commit" in agents
    initial = (
        REPO_ROOT / ".tools/work-package-orchestrator/prompts" / INITIAL_PROMPT
    ).read_text(encoding="utf-8")
    follow_up = (
        REPO_ROOT / ".tools/work-package-orchestrator/prompts" / FOLLOW_UP_PROMPT
    ).read_text(encoding="utf-8")
    for text in (initial, follow_up):
        assert "Git" in text or "git" in text
        assert "commit" in text.lower()
    harness = (REPO_ROOT / ".tools/agent-harness/harness.py").read_text(
        encoding="utf-8"
    )
    assert "autonomous" in harness
    assert "deny" in harness


def test_matrix_expected_test_modules_exist() -> None:
    tests = REPO_ROOT / ".tools/work-package-orchestrator/tests"
    expected = {
        "test_modular_installer.py",
        "test_provider_neutral_orchestrator.py",
        "test_import_agent_bundle.py",
        "test_follow_up_work_package_prompt.py",
        "test_repository_layout.py",
        "test_workflow_matrix.py",
        "test_import_chatgpt_bundle.py",
        "test_apply_project_bundle.py",
        "test_run_work_packages.py",
        "conftest.py",
    }
    present = {path.name for path in tests.glob("*.py")}
    assert expected <= present


def test_matrix_provider_conflict_rejected_before_mutation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    installer = load_installer()
    target = make_fresh_repo(tmp_path, platform="cursor")
    install_tooling(installer, target, platform="cursor")
    config_path = target / ".tools/work-package-orchestrator/config/orchestrator.json"
    before = config_path.read_bytes()
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "install_agent_tooling.py",
            str(target),
            "--platform",
            "codex",
            "--components",
            "harness,orchestrator",
            "--yes",
        ],
    )
    assert installer.main() == 1
    assert config_path.read_bytes() == before
    assert not (target / ".codex").exists()
    assert (target / ".cursor").is_dir()
