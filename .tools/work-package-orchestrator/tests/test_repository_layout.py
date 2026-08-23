from __future__ import annotations

import re
from pathlib import Path

TOOL_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = TOOL_ROOT.parents[1]
GUIDE = REPO_ROOT / "docs/guides/agent-harness-existing-repository.md"


def test_required_orchestrator_files_exist() -> None:
    """Ensure the overlay remains complete inside any target repository."""
    required = [
        REPO_ROOT / "AGENTS.md",
        REPO_ROOT / "import_agent_bundle.py",
        REPO_ROOT / "import_chatgpt_bundle.py",
        REPO_ROOT / "README.md",
        REPO_ROOT / "LICENSE",
        REPO_ROOT / ".gitignore",
        REPO_ROOT / ".agent-state/status.example.json",
        REPO_ROOT / ".agent-state/.gitignore",
        REPO_ROOT / "docs/source/README.md",
        REPO_ROOT / "docs/architecture/decisions.md",
        REPO_ROOT / "docs/architecture/domain-model.md",
        REPO_ROOT / "docs/architecture/target-architecture.md",
        REPO_ROOT / "docs/work-packages/README.md",
        REPO_ROOT / "docs/work-packages/manifest.yaml",
        REPO_ROOT / "docs/work-packages/WP-001-example.md",
        REPO_ROOT / "docs/work-packages/_work-package-template.md",
        GUIDE,
        TOOL_ROOT / ".gitignore",
        TOOL_ROOT / ".python-version",
        TOOL_ROOT / "README.md",
        TOOL_ROOT / "apply_to_repo.py",
        TOOL_ROOT / "apply_project_bundle.py",
        TOOL_ROOT / "run_work_packages.py",
        TOOL_ROOT / "config/orchestrator.json",
        TOOL_ROOT / "config/work-package-prompt.md",
        TOOL_ROOT / "prompts/chatgpt-pro-create-agent-work-packages.md",
        TOOL_ROOT / "prompts/chatgpt-pro-create-follow-up-work-packages.md",
        TOOL_ROOT / "prompts/legacy_chatgpt-pro-create-work-packages.md",
        TOOL_ROOT / "pyproject.toml",
        TOOL_ROOT / "uv.lock",
    ]
    assert all(path.is_file() for path in required)


def test_namespaced_readme_is_self_contained() -> None:
    """Keep setup instructions available when a target README is preserved by Merge."""
    guide = (TOOL_ROOT / "README.md").read_text(encoding="utf-8")
    root_guide = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert guide == root_guide
    assert "Installing the agent CLI (Cursor or Codex)" in guide
    assert "Authenticating the agent CLI" in guide
    assert "Configuring the selected provider" in guide
    assert "codex exec" in guide
    assert "apply_to_repo.py" in guide
    assert "ChatGPT Pro" in guide
    assert "import_agent_bundle.py" in guide
    assert "import_chatgpt_bundle.py" in guide
    assert "project_orchestrator_bundle.validation-errors.txt" in guide
    assert "project_orchestrator_bundle/" in guide
    assert "exactly one canonical location: `docs/`" in guide
    assert "docs/source/README.md" in guide
    assert "docs/architecture/*.md" in guide
    assert "uv run --project .tools/work-package-orchestrator" in guide
    assert "uv sync" in guide
    assert "--locked" in guide
    assert "chatgpt-pro-create-follow-up-work-packages.md" in guide
    assert "follow_up_work_packages_bundle.zip" in guide
    assert "append-only" in guide
    assert "--from" in guide
    assert "--rerun-completed" in guide


def test_preferred_initial_flow_is_provider_neutral() -> None:
    """Preferred planning docs must route to the neutral importer and bundle type."""
    text = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    preferred, _, legacy = text.partition("## Legacy Cursor importer compatibility")
    assert preferred
    assert legacy
    assert "work-package-project-layer" in preferred
    assert "python3 import_agent_bundle.py" in preferred
    assert "python3 import_chatgpt_bundle.py" not in preferred
    assert "Legacy Cursor" in legacy or "legacy Cursor" in legacy
    assert "import_chatgpt_bundle.py" in legacy
    assert "cursor-work-package-project-layer" in legacy
    assert "legacy_chatgpt-pro-create-work-packages.md" in legacy


def test_prompt_files_contain_only_chatgpt_prompt_text() -> None:
    """Operator instructions belong in README sections, not prompt files."""
    forbidden = (
        "# Prompt for ChatGPT Pro",
        "Copy the complete prompt below",
        "Import the returned ZIP",
        "Apply the returned ZIP",
        "import_agent_bundle.py",
        "import_chatgpt_bundle.py",
    )
    for name in (
        "chatgpt-pro-create-agent-work-packages.md",
        "chatgpt-pro-create-follow-up-work-packages.md",
        "legacy_chatgpt-pro-create-work-packages.md",
    ):
        text = (TOOL_ROOT / "prompts" / name).read_text(encoding="utf-8")
        assert text.startswith("You are "), name
        for token in forbidden:
            assert token not in text, f"{name} must not contain {token!r}"


def test_fresh_repository_bootstrap_documents_cursor_and_codex() -> None:
    """Canonical guide must document an executable from-scratch bootstrap path."""
    text = GUIDE.read_text(encoding="utf-8")
    assert "## Fresh repository bootstrap" in text
    bootstrap = text.split("## Fresh repository bootstrap", 1)[1]
    bootstrap = bootstrap.split("## 2. Always start with a dry run", 1)[0]
    assert "--platform cursor" in bootstrap
    assert "--platform codex" in bootstrap
    assert "git -C ../new_project init" in bootstrap
    assert re.search(
        r"--platform\s+codex[\s\S]*?git -C \.\./new_project init"
        r"|git -C \.\./new_project init[\s\S]*?--platform\s+codex",
        bootstrap,
    )
    assert "--profile generic" in bootstrap
    assert "python3 import_agent_bundle.py" in bootstrap
    assert "Overwrite does **not** delete or replace" in text
    assert ".agent-state" in text
    assert "docs/source" in text
    assert "docs/architecture" in text
    assert "docs/work-packages" in text
    # Overwrite must not be described as deleting planning/state surfaces.
    overwrite_section = text.split("### Overwrite", 1)[1].split("## 4.", 1)[0]
    assert "does **not** delete or replace" in overwrite_section
    assert all(
        path in overwrite_section
        for path in (
            ".agent-state",
            "docs/source",
            "docs/architecture",
            "docs/work-packages",
        )
    )
    assert "not a provider-migration mechanism" in overwrite_section
