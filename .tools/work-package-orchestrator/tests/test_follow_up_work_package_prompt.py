from __future__ import annotations

from pathlib import Path

TOOL_ROOT = Path(__file__).resolve().parents[1]
PROMPT_PATH = TOOL_ROOT / "prompts/chatgpt-pro-create-follow-up-work-packages.md"


def prompt_text() -> str:
    """Return prompt contents with wrapping collapsed for structural checks."""
    return " ".join(PROMPT_PATH.read_text(encoding="utf-8").split())


def test_follow_up_prompt_exists() -> None:
    assert PROMPT_PATH.is_file()


def test_prompt_names_exact_output_zip() -> None:
    text = prompt_text()
    assert "follow_up_work_packages_bundle.zip" in text
    assert "no enclosing wrapper directory" in text


def test_prompt_allows_only_complete_manifest_and_new_wp_files() -> None:
    text = prompt_text()
    assert "docs/work-packages/manifest.yaml" in text
    assert "docs/work-packages/WP-NNN-<follow-up-specific-slug>.md" in text
    assert "complete updated manifest" in text
    assert "only the newly created WP Markdown files" in text


def test_prompt_requires_historical_manifest_entries_unchanged() -> None:
    text = prompt_text()
    assert "Existing manifest entries remain byte-for-byte" in text
    assert "Existing IDs, titles, paths, dependency lists, enabled flags" in text
    assert "no historical manifest entry changed" in text


def test_prompt_prohibits_including_historical_wp_files() -> None:
    text = prompt_text()
    assert "any existing WP Markdown file" in text
    assert "no historical WP is included or modified" in text
    assert "immutable historical planning records" in text


def test_prompt_prohibits_bundle_manifest_json() -> None:
    text = prompt_text()
    assert "_bundle_manifest.json" in text
    assert "The ZIP must not contain:" in text


def test_prompt_prohibits_modifying_stable_and_runtime_paths() -> None:
    text = prompt_text()
    for token in (
        ".agent-state/**",
        "docs/architecture/**",
        "docs/source/**",
        ".tools/**",
        ".cursor/**",
        ".codex/**",
        "application code",
        "application tests",
        "dependency files",
        "lockfiles",
    ):
        assert token in text


def test_prompt_requires_next_consecutive_id() -> None:
    text = prompt_text()
    assert "exactly one greater than the numerically highest existing ID" in text
    assert "the first new ID is exactly the next consecutive ID" in text
    assert "Existing IDs must never be reused" in text


def test_prompt_requires_backward_only_dependencies() -> None:
    text = prompt_text()
    assert "never later packages" in text
    assert "every dependency points backward" in text
    assert "No dependency cycle is permitted" in text


def test_prompt_requires_exact_manifest_wp_command_identity() -> None:
    text = prompt_text()
    assert "appear verbatim in both the" in text
    assert (
        "WP and manifest IDs, titles, dependencies, enabled flags, "
        "and commands match exactly"
    ) in text


def test_prompt_requires_completion_report_path_and_fields() -> None:
    text = prompt_text()
    assert ".agent-state/reports/<WP-ID>.json" in text
    for field in (
        "work_package",
        "status",
        "summary",
        "files_changed",
        "interfaces_added_or_changed",
        "verification",
        "architecture_decisions",
        "deviations",
        "remaining_issues",
    ):
        assert field in text


def test_prompt_prohibits_autonomous_git_mutations() -> None:
    text = prompt_text()
    assert "prohibit autonomous Git mutations" in text
    for action in (
        "stage files",
        "commit",
        "push",
        "pull",
        "fetch",
        "restore",
        "reset",
        "stash",
        "merge",
        "rebase",
        "cherry-pick",
    ):
        assert action in text
    assert "must not override the repository-global autonomous Git policy" in text


def test_prompt_distinguishes_wp_checks_from_global_quality_gate() -> None:
    text = prompt_text()
    assert (
        "Repository-global checks are independently enforced by the shared harness"
    ) in text
    assert "Do not duplicate the complete repository-global" in text
    assert "Never substitute an LLM review" in text


def test_prompt_uses_provider_neutral_terminology() -> None:
    text = prompt_text()
    assert "Do not create duplicated Cursor and Codex work packages" in text
    assert "exactly one provider-neutral follow-up sequence" in text
    assert "implementation agent" in text
    assert "selected agent provider" in text
    assert "Cursor Auto context" not in text
    assert "future Cursor agent" not in text
    assert "Cursor implementation package" not in text


def test_prompt_does_not_require_future_access_to_uploaded_context() -> None:
    text = prompt_text()
    assert "No implementation-time work package may depend on access to" in text
    assert "the uploaded repository ZIP" in text
    assert "surrounding ChatGPT conversation" in text
    assert "no package depends on future access to upload-only context" in text
    assert "distilled into the new work packages" in text


def test_prompt_does_not_tell_user_to_use_complete_bundle_importers() -> None:
    text = prompt_text()
    assert "import_agent_bundle.py" not in text
    assert "import_chatgpt_bundle.py" not in text
    assert "complete-bundle importer" in text


def test_outer_introduction_accepts_any_follow_up_context() -> None:
    text = prompt_text()
    assert "ZIP of the complete current repository" in text
    assert "No specific filename is required for follow-up context." in text
    assert "any combination of ZIP archives, individual documents" in text
