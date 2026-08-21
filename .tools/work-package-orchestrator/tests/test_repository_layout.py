from __future__ import annotations

from pathlib import Path

TOOL_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = TOOL_ROOT.parents[1]


def test_required_orchestrator_files_exist() -> None:
    """Ensure the overlay remains complete inside any target repository."""
    required = [
        REPO_ROOT / "AGENTS.md",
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
        TOOL_ROOT / "prompts/chatgpt-pro-create-work-packages.md",
        TOOL_ROOT / "pyproject.toml",
        TOOL_ROOT / "uv.lock",
    ]
    assert all(path.is_file() for path in required)


def test_namespaced_readme_is_self_contained() -> None:
    """Keep setup instructions available when a target README is preserved by Merge."""
    guide = (TOOL_ROOT / "README.md").read_text(encoding="utf-8")
    root_guide = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert guide == root_guide
    assert "Installing the Cursor CLI" in guide
    assert "apply_to_repo.py" in guide
    assert "ChatGPT Pro" in guide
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
