from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
INSTALLER_PATH = REPO_ROOT / "install_agent_tooling.py"


def load_installer() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "modular_installer_under_test", INSTALLER_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_component_parser_is_explicit_and_strict() -> None:
    installer = load_installer()

    assert installer.parse_components("harness") == frozenset({"harness"})
    assert installer.parse_components("harness,orchestrator") == frozenset(
        {"harness", "orchestrator"}
    )


def test_harness_only_codex_install_materializes_no_cursor_root(tmp_path: Path) -> None:
    installer = load_installer()
    target = tmp_path / "target"
    target.mkdir()
    (target / ".git").mkdir()
    roots = installer.copy_roots_for(REPO_ROOT, frozenset({"harness"}))

    installer.apply_installation(
        source_root=REPO_ROOT,
        target_root=target,
        roots=roots,
        decisions={},
        platform="codex",
        components=frozenset({"harness"}),
        profile="python",
        repair_rounds=2,
    )

    assert (target / ".codex/hooks.json").is_file()
    assert (target / ".codex/rules/git.rules").is_file()
    assert not (target / ".cursor").exists()
    assert (target / "docs/guides/agent-harness-existing-repository.md").is_file()
    config = json.loads(
        (target / ".tools/agent-harness/config/harness.json").read_text(
            encoding="utf-8"
        )
    )
    assert config["repair"]["max_rounds"] == 2
    assert config["quality_gate"]["commands"][0].startswith(
        "uv run --frozen --no-sync ruff"
    )
    assert not (target / ".tools/work-package-orchestrator").exists()
    agents = (target / "AGENTS.md").read_text(encoding="utf-8")
    assert agents.count(installer.AGENTS_BEGIN) == 1


def test_hook_merge_preserves_existing_handlers() -> None:
    installer = load_installer()
    existing = {
        "version": 1,
        "hooks": {"stop": [{"command": "./existing.sh"}]},
    }
    addition = {
        "version": 1,
        "hooks": {"stop": [{"command": "./harness.sh"}]},
    }

    merged = installer.merge_hooks(existing, addition, platform="cursor")
    merged_again = installer.merge_hooks(merged, addition, platform="cursor")

    assert merged_again["version"] == 1
    assert merged_again["hooks"]["stop"] == [
        {"command": "./existing.sh"},
        {"command": "./harness.sh"},
    ]


def test_fresh_cursor_hooks_include_version(tmp_path: Path) -> None:
    installer = load_installer()
    target = tmp_path / "target"
    target.mkdir()
    (target / ".git").mkdir()
    roots = installer.copy_roots_for(REPO_ROOT, frozenset({"harness"}))

    installer.apply_installation(
        source_root=REPO_ROOT,
        target_root=target,
        roots=roots,
        decisions={},
        platform="cursor",
        components=frozenset({"harness"}),
        profile="generic",
        repair_rounds=1,
    )

    hooks = json.loads((target / ".cursor/hooks.json").read_text(encoding="utf-8"))
    assert hooks["version"] == 1
    assert "beforeShellExecution" in hooks["hooks"]
    assert "stop" in hooks["hooks"]


def test_fresh_codex_hooks_omit_version(tmp_path: Path) -> None:
    installer = load_installer()
    target = tmp_path / "target"
    target.mkdir()
    (target / ".git").mkdir()
    roots = installer.copy_roots_for(REPO_ROOT, frozenset({"harness"}))

    installer.apply_installation(
        source_root=REPO_ROOT,
        target_root=target,
        roots=roots,
        decisions={},
        platform="codex",
        components=frozenset({"harness"}),
        profile="generic",
        repair_rounds=1,
    )

    hooks = json.loads((target / ".codex/hooks.json").read_text(encoding="utf-8"))
    assert "version" not in hooks
    assert "description" in hooks
    assert set(hooks["hooks"]) >= {"UserPromptSubmit", "PreToolUse", "Stop"}


def test_codex_hook_repair_strips_obsolete_version_only(tmp_path: Path) -> None:
    installer = load_installer()
    target = tmp_path / "target"
    target.mkdir()
    (target / ".git").mkdir()
    codex_root = target / ".codex"
    codex_root.mkdir()
    foreign = {"hooks": [{"type": "command", "command": "./foreign.sh"}]}
    (codex_root / "hooks.json").write_text(
        json.dumps(
            {
                "version": 1,
                "description": "keep this description",
                "hooks": {"SessionStart": [foreign]},
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    roots = installer.copy_roots_for(REPO_ROOT, frozenset({"harness"}))

    installer.apply_installation(
        source_root=REPO_ROOT,
        target_root=target,
        roots=roots,
        decisions={},
        platform="codex",
        components=frozenset({"harness"}),
        profile="generic",
        repair_rounds=1,
    )

    hooks = json.loads((codex_root / "hooks.json").read_text(encoding="utf-8"))
    assert "version" not in hooks
    assert hooks["description"] == "keep this description"
    assert hooks["hooks"]["SessionStart"] == [foreign]
    assert "Stop" in hooks["hooks"]


def test_codex_hook_merge_is_idempotent(tmp_path: Path) -> None:
    installer = load_installer()
    target = tmp_path / "target"
    target.mkdir()
    (target / ".git").mkdir()
    roots = installer.copy_roots_for(REPO_ROOT, frozenset({"harness"}))

    installer.apply_installation(
        source_root=REPO_ROOT,
        target_root=target,
        roots=roots,
        decisions={},
        platform="codex",
        components=frozenset({"harness"}),
        profile="generic",
        repair_rounds=1,
    )
    first = json.loads((target / ".codex/hooks.json").read_text(encoding="utf-8"))
    installer.apply_installation(
        source_root=REPO_ROOT,
        target_root=target,
        roots=roots,
        decisions={},
        platform="codex",
        components=frozenset({"harness"}),
        profile="generic",
        repair_rounds=1,
    )
    second = json.loads((target / ".codex/hooks.json").read_text(encoding="utf-8"))

    assert first == second
    for event, handlers in second["hooks"].items():
        managed = [item for item in handlers if installer.is_managed_harness_hook(item)]
        assert len(managed) == len(
            [
                item
                for item in first["hooks"][event]
                if installer.is_managed_harness_hook(item)
            ]
        )


def test_python_profile_always_contains_ruff_and_mypy(tmp_path: Path) -> None:
    installer = load_installer()
    (tmp_path / "src").mkdir()

    commands = installer.python_profile_commands(tmp_path)

    assert any("ruff format --check" in command for command in commands)
    assert any("ruff check" in command for command in commands)
    assert any("mypy src" in command for command in commands)


def build_minimal_orchestrator_distribution(source: Path) -> None:
    """Create the exact source roots needed by an orchestrator-only install."""
    source_tool = source / ".tools/work-package-orchestrator"
    source_tool.parent.mkdir(parents=True)
    import shutil

    shutil.copytree(REPO_ROOT / ".tools/work-package-orchestrator", source_tool)
    (source / ".agent-state/reports").mkdir(parents=True)
    (source / ".agent-state/.gitignore").write_text(
        "status.json\nreports/*.json\n!reports/.gitkeep\n",
        encoding="utf-8",
    )
    for relative in ("docs/source", "docs/architecture", "docs/work-packages"):
        directory = source / relative
        directory.mkdir(parents=True)
        (directory / "README.md").write_text("placeholder\n", encoding="utf-8")
    (source / "docs/guides").mkdir(parents=True)
    (source / "docs/guides/agent-harness-existing-repository.md").write_text(
        "# Setup guide\n", encoding="utf-8"
    )
    (source / "import_chatgpt_bundle.py").write_text(
        "#!/usr/bin/env python3\n", encoding="utf-8"
    )
    (source / "import_agent_bundle.py").write_text(
        "#!/usr/bin/env python3\n", encoding="utf-8"
    )


def test_orchestrator_only_without_harness_disables_global_gate(
    tmp_path: Path,
) -> None:
    installer = load_installer()
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (target / ".git").mkdir()
    build_minimal_orchestrator_distribution(source)
    roots = installer.copy_roots_for(source, frozenset({"orchestrator"}))

    installer.apply_installation(
        source_root=source,
        target_root=target,
        roots=roots,
        decisions={},
        platform="codex",
        components=frozenset({"orchestrator"}),
        profile="generic",
        repair_rounds=1,
    )

    config = json.loads(
        (
            target / ".tools/work-package-orchestrator/config/orchestrator.json"
        ).read_text(encoding="utf-8")
    )
    assert config["agent"]["provider"] == "codex"
    assert config["global_gate"]["enabled"] is False
    assert not (target / ".codex").exists()
    assert (target / "import_agent_bundle.py").is_file()
    assert (target / ".tools/work-package-orchestrator/uv.lock").is_file()
    prompt_dir = target / ".tools/work-package-orchestrator/prompts"
    initial = "chatgpt-pro-create-agent-work-packages.md"
    follow_up = "chatgpt-pro-create-follow-up-work-packages.md"
    assert (prompt_dir / initial).is_file()
    assert (prompt_dir / follow_up).is_file()
    assert (target / "docs/guides/agent-harness-existing-repository.md").is_file()
    gitignore = (target / ".gitignore").read_text(encoding="utf-8")
    assert "/follow_up_work_packages_bundle.zip" in gitignore
    agents = (target / "AGENTS.md").read_text(encoding="utf-8")
    assert "deterministic quality gate" not in agents


def test_apply_installation_rolls_back_every_managed_path_on_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    installer = load_installer()
    target = tmp_path / "target"
    target.mkdir()
    (target / ".git").mkdir()
    (target / "AGENTS.md").write_text("original agents\n", encoding="utf-8")
    (target / ".gitignore").write_text("original ignore\n", encoding="utf-8")
    roots = installer.copy_roots_for(REPO_ROOT, frozenset({"harness"}))

    def fail_platform(*args: object, **kwargs: object) -> None:
        raise installer.InstallerError("simulated platform failure")

    monkeypatch.setattr(installer, "materialize_platform", fail_platform)

    with pytest.raises(installer.InstallerError, match="simulated platform failure"):
        installer.apply_installation(
            source_root=REPO_ROOT,
            target_root=target,
            roots=roots,
            decisions={},
            platform="codex",
            components=frozenset({"harness"}),
            profile="python",
            repair_rounds=1,
        )

    assert not (target / ".tools/agent-harness").exists()
    assert not (target / ".codex").exists()
    assert (target / "AGENTS.md").read_text(encoding="utf-8") == "original agents\n"
    assert (target / ".gitignore").read_text(encoding="utf-8") == "original ignore\n"


def test_merge_missing_never_follows_existing_target_symlink(tmp_path: Path) -> None:
    installer = load_installer()
    source = tmp_path / "source"
    target = tmp_path / "target"
    outside = tmp_path / "outside"
    (source / "nested").mkdir(parents=True)
    (source / "nested/payload.txt").write_text("payload\n", encoding="utf-8")
    target.mkdir()
    outside.mkdir()
    (target / "nested").symlink_to(outside, target_is_directory=True)

    installer.merge_missing(source, target, frozenset())

    assert not (outside / "payload.txt").exists()
    assert (target / "nested").is_symlink()


def test_hook_merge_replaces_older_managed_handler_without_touching_other_hooks() -> (
    None
):
    installer = load_installer()
    existing = {
        "version": 1,
        "hooks": {
            "stop": [
                {"command": "./unrelated.sh"},
                {
                    "command": (
                        "python3 .tools/agent-harness/harness.py "
                        "hook --platform cursor --event old-stop"
                    )
                },
            ]
        },
    }
    addition = {
        "version": 1,
        "hooks": {
            "stop": [
                {
                    "command": (
                        "python3 .tools/agent-harness/harness.py "
                        "hook --platform cursor --event stop"
                    )
                }
            ]
        },
    }

    merged = installer.merge_hooks(existing, addition, platform="cursor")

    assert merged["hooks"]["stop"] == [
        {"command": "./unrelated.sh"},
        addition["hooks"]["stop"][0],
    ]


def test_validation_rejects_symlink_below_existing_platform_root(
    tmp_path: Path,
) -> None:
    installer = load_installer()
    target = tmp_path / "target"
    outside = tmp_path / "outside"
    target.mkdir()
    outside.mkdir()
    (target / ".git").mkdir()
    (target / ".codex").mkdir()
    (target / ".codex/rules").symlink_to(outside, target_is_directory=True)
    roots = installer.copy_roots_for(REPO_ROOT, frozenset({"harness"}))

    with pytest.raises(installer.InstallerError, match="symbolic-link component"):
        installer.validate_managed_targets(
            target,
            roots,
            platform="codex",
            harness_available=True,
            components=frozenset({"harness"}),
        )


def _write_orchestrator_config(target: Path, payload: dict[str, object]) -> Path:
    path = target / ".tools/work-package-orchestrator/config/orchestrator.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def _fresh_git_target(tmp_path: Path) -> Path:
    target = tmp_path / "target"
    target.mkdir()
    (target / ".git").mkdir()
    return target


def _validate(
    installer: ModuleType,
    target: Path,
    *,
    platform: str,
    allow_non_git: bool = False,
    components: frozenset[str] | None = None,
) -> None:
    installer.validate_environment(
        source_root=REPO_ROOT,
        target_root=target,
        components=components or frozenset({"harness"}),
        platform=platform,
        repair_rounds=1,
        allow_non_git=allow_non_git,
        configure_python=False,
        profile="generic",
    )


@pytest.mark.parametrize(
    ("payload", "platform"),
    [
        (
            {
                "agent": {
                    "provider": "cursor",
                    "command": ["agent"],
                    "prompt_via_stdin": False,
                }
            },
            "cursor",
        ),
        (
            {
                "agent": {
                    "provider": "codex",
                    "command": ["codex"],
                    "prompt_via_stdin": True,
                }
            },
            "codex",
        ),
        (
            {"cursor_command": ["agent", "--print"], "prompt_via_stdin": False},
            "cursor",
        ),
    ],
)
def test_matching_existing_provider_is_accepted(
    tmp_path: Path,
    payload: dict[str, object],
    platform: str,
) -> None:
    installer = load_installer()
    target = _fresh_git_target(tmp_path)
    _write_orchestrator_config(target, payload)

    _validate(installer, target, platform=platform)


@pytest.mark.parametrize(
    ("payload", "platform", "pattern"),
    [
        (
            {
                "agent": {
                    "provider": "cursor",
                    "command": ["agent"],
                    "prompt_via_stdin": False,
                }
            },
            "codex",
            r"Configured provider is cursor",
        ),
        (
            {
                "agent": {
                    "provider": "codex",
                    "command": ["codex"],
                    "prompt_via_stdin": True,
                }
            },
            "cursor",
            r"Configured provider is codex",
        ),
        (
            {"cursor_command": ["agent", "--print"], "prompt_via_stdin": False},
            "codex",
            r"Configured provider is cursor",
        ),
        (
            {"timeout_seconds": 7200},
            "codex",
            r"cannot be classified safely",
        ),
        (
            {
                "agent": {"provider": "cursor", "command": ["agent"]},
                "cursor_command": ["agent"],
            },
            "codex",
            r"contradictory v1/v2",
        ),
    ],
)
def test_provider_mismatch_or_ambiguous_config_is_rejected(
    tmp_path: Path,
    payload: dict[str, object],
    platform: str,
    pattern: str,
) -> None:
    installer = load_installer()
    target = _fresh_git_target(tmp_path)
    config_path = _write_orchestrator_config(target, payload)
    before = config_path.read_text(encoding="utf-8")

    with pytest.raises(installer.InstallerError, match=pattern):
        _validate(installer, target, platform=platform)

    assert config_path.read_text(encoding="utf-8") == before
    assert not (target / ".tools/agent-harness").exists()
    assert not (target / f".{platform}").exists()


@pytest.mark.parametrize("on_conflict", ["merge", "overwrite"])
def test_provider_rejection_applies_for_merge_and_overwrite(
    tmp_path: Path,
    on_conflict: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    installer = load_installer()
    target = _fresh_git_target(tmp_path)
    config_path = _write_orchestrator_config(
        target,
        {
            "agent": {
                "provider": "cursor",
                "command": ["agent"],
                "prompt_via_stdin": False,
            }
        },
    )
    before = config_path.read_text(encoding="utf-8")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "install_agent_tooling.py",
            str(target),
            "--platform",
            "codex",
            "--components",
            "harness",
            "--on-conflict",
            on_conflict,
            "--yes",
        ],
    )

    assert installer.main() == 1
    assert config_path.read_text(encoding="utf-8") == before
    assert not (target / ".tools/agent-harness").exists()
    assert not (target / ".codex").exists()


@pytest.mark.parametrize(
    "components",
    ["harness", "orchestrator", "harness,orchestrator"],
)
def test_codex_rejects_non_git_even_with_allow_non_git(
    tmp_path: Path,
    components: str,
) -> None:
    installer = load_installer()
    target = tmp_path / "target"
    target.mkdir()
    marker = target / "untouched.txt"
    marker.write_text("keep\n", encoding="utf-8")

    with pytest.raises(
        installer.InstallerError,
        match=r"git init.*Codex Exec.*hooks require Git",
    ):
        _validate(
            installer,
            target,
            platform="codex",
            allow_non_git=True,
            components=frozenset(item.strip() for item in components.split(",")),
        )

    assert marker.read_text(encoding="utf-8") == "keep\n"
    assert not (target / ".tools").exists()
    assert not (target / ".codex").exists()
    assert list(target.iterdir()) == [marker]


def test_codex_accepts_git_target_with_allow_non_git(tmp_path: Path) -> None:
    installer = load_installer()
    target = _fresh_git_target(tmp_path)

    _validate(installer, target, platform="codex", allow_non_git=True)


def test_cursor_allows_non_git_with_flag(tmp_path: Path) -> None:
    installer = load_installer()
    target = tmp_path / "target"
    target.mkdir()

    _validate(installer, target, platform="cursor", allow_non_git=True)
