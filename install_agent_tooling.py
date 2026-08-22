#!/usr/bin/env python3
"""Install the shared agent harness and/or work-package orchestrator.

The installer is dependency-free and supports Linux, macOS, and WSL. It deliberately
excludes native Windows. Existing Cursor-only installations remain supported by the
legacy ``.tools/work-package-orchestrator/apply_to_repo.py`` script; this is the
modular path.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, cast

import tomllib

COMPONENTS = frozenset({"harness", "orchestrator"})
PLATFORMS = frozenset({"cursor", "codex"})
PROFILES = frozenset({"generic", "python"})
AGENTS_BEGIN = "<!-- agent-harness:begin -->"
AGENTS_END = "<!-- agent-harness:end -->"
GITIGNORE_BEGIN = "# agent-harness:begin"
GITIGNORE_END = "# agent-harness:end"


def render_agents_block(*, harness_available: bool) -> str:
    """Render the managed agent policy for the components available in the target."""
    quality_lines = (
        "- Follow the repository-global deterministic quality gate in\n"
        "  `.tools/agent-harness/config/harness.json`; do not replace Ruff, mypy, "
        "tests, or other configured commands with an LLM-only review.\n"
        "- A task is not complete while the repository-global quality gate is "
        "failing.\n"
        if harness_available
        else ""
    )
    return f"""{AGENTS_BEGIN}
## Shared agent tooling

{quality_lines}- Read-only Git inspection is allowed: `git status`, `git diff`,
  `git log`, `git show`,
  `git rev-parse`, and `git ls-files`.
- In interactive work, initiate a Git mutation only when the user explicitly
  requested it
  in the current task. The selected platform must request approval before execution.
- In autonomous work-package runs, all Git mutations are forbidden, including staging,
  commits, restore/reset/clean, branch or tag changes, merge/rebase/cherry-pick, stash,
  fetch/pull, and push.
- Never discard unrelated user changes.
{AGENTS_END}
"""


def render_gitignore_block(
    *, harness_available: bool, orchestrator_installed: bool
) -> str:
    """Render generated-state and neutral bundle handoff ignores."""
    lines = [GITIGNORE_BEGIN]
    if harness_available:
        lines.append(".agent-state/harness/")
    if orchestrator_installed:
        lines.extend(
            [
                "/project_orchestrator_bundle.zip",
                "/project_orchestrator_bundle/",
                "/project_orchestrator_bundle.validation-errors.txt",
                "/follow_up_work_packages_bundle.zip",
            ]
        )
    lines.append(GITIGNORE_END)
    return "\n".join(lines) + "\n"


class InstallerError(RuntimeError):
    """Raised when installation cannot continue safely."""


class UserAbort(InstallerError):
    """Raised when the user declines a reviewed installation plan."""


class ConflictAction(str, Enum):
    """How to handle an existing managed directory."""

    MERGE = "merge"
    OVERWRITE = "overwrite"
    ABORT = "abort"


class RootKind(str, Enum):
    """Whether a managed root may be replaced or only safely seeded."""

    REPLACEABLE = "replaceable"
    SEED = "seed"


@dataclass(frozen=True, slots=True)
class CopyRoot:
    """One component root to copy into the target repository."""

    source: Path
    relative_target: Path
    kind: RootKind = RootKind.REPLACEABLE
    exclude_names: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class PlanItem:
    """One reviewed installation action."""

    action: str
    path: Path
    details: str


@dataclass(frozen=True, slots=True)
class ConfigDisposition:
    """Whether an active config file will be written or preserved."""

    configure: bool
    action: str
    path: Path
    details: str


@dataclass(frozen=True, slots=True)
class PathSnapshot:
    """Restorable snapshot of one target path."""

    path: Path
    existed: bool
    backup: Path | None


HARNESS_ROOT = Path(".tools/agent-harness")
HARNESS_CONFIG = Path(".tools/agent-harness/config/harness.json")
ORCHESTRATOR_ROOT = Path(".tools/work-package-orchestrator")
ORCHESTRATOR_CONFIG = Path(".tools/work-package-orchestrator/config/orchestrator.json")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description=(
            "Install the shared Cursor/Codex harness and/or autonomous work-package "
            "orchestrator into an existing repository."
        )
    )
    parser.add_argument("target", type=Path, help="Existing target repository.")
    parser.add_argument(
        "--platform",
        required=True,
        choices=sorted(PLATFORMS),
        help="Materialize exactly one agent platform in the target repository.",
    )
    parser.add_argument(
        "--components",
        required=True,
        help="Comma-separated selection: harness, orchestrator, or both.",
    )
    parser.add_argument(
        "--profile",
        choices=sorted(PROFILES),
        default="generic",
        help=(
            "Quality-gate profile. Python configures Ruff, mypy, and pytest commands; "
            "generic installs a disabled gate for manual command configuration."
        ),
    )
    parser.add_argument(
        "--configure-python",
        action="store_true",
        help=(
            "Explicitly allow `uv add --dev ruff mypy pytest` and conservative missing "
            "tool-section additions to pyproject.toml."
        ),
    )
    parser.add_argument(
        "--repair-rounds",
        type=int,
        default=1,
        help=(
            "Repository-global maximum automatic repair rounds after a failing stop "
            "gate. Default: 1; zero disables auto-repair."
        ),
    )
    parser.add_argument(
        "--on-conflict",
        choices=("ask", "merge", "overwrite", "abort"),
        default="ask",
        help="Conflict policy for managed component roots.",
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--allow-non-git", action="store_true")
    return parser.parse_args(argv)


def source_root_from_script(script_path: Path | None = None) -> Path:
    """Return the distribution repository root."""
    return (script_path or Path(__file__)).resolve().parent


def parse_components(raw: str) -> frozenset[str]:
    """Parse and validate a comma-separated component selection."""
    values = frozenset(item.strip().lower() for item in raw.split(",") if item.strip())
    if not values or not values.issubset(COMPONENTS):
        raise InstallerError(
            "--components must contain harness, orchestrator, or harness,orchestrator."
        )
    return values


def harness_available_after_install(
    target_root: Path, components: frozenset[str]
) -> bool:
    """Return whether the shared harness will exist after this installation."""
    return (
        "harness" in components
        or (target_root / ".tools/agent-harness/harness.py").is_file()
    )


def target_has_git(target_root: Path) -> bool:
    """Return whether the target looks Git-initialized (``.git`` file or directory)."""
    git_marker = target_root / ".git"
    return git_marker.is_dir() or git_marker.is_file()


def resolve_existing_provider(target_root: Path, *, requested: str) -> str | None:
    """Detect the already-configured provider, or ``None`` when no config exists.

    Raises ``InstallerError`` when a config is present but cannot be classified safely
    as exactly ``cursor`` or ``codex``.
    """
    path = target_root / ".tools/work-package-orchestrator/config/orchestrator.json"
    migration_tail = (
        f"Requested provider is {requested}. A provider switch or unknown legacy "
        "configuration must be reviewed and migrated manually; the installer will "
        "not mutate it."
    )
    if not path.is_file():
        return None
    try:
        raw: object = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise InstallerError(
            "Existing orchestrator.json is not valid JSON and cannot be classified "
            f"safely as cursor or codex ({error}). {migration_tail}"
        ) from error
    if not isinstance(raw, dict):
        raise InstallerError(
            "Existing orchestrator.json is not a JSON object and cannot be "
            f"classified safely as cursor or codex. {migration_tail}"
        )
    data = cast(dict[str, Any], raw)
    has_agent = "agent" in data
    has_legacy_cursor_command = "cursor_command" in data
    if has_agent and has_legacy_cursor_command:
        raise InstallerError(
            "Existing orchestrator.json contains contradictory v1/v2 evidence "
            f"(both agent and cursor_command). {migration_tail}"
        )
    if has_agent:
        agent = data["agent"]
        if not isinstance(agent, dict):
            raise InstallerError(
                "Existing orchestrator.json has a non-object agent field and cannot "
                f"be classified safely as cursor or codex. {migration_tail}"
            )
        provider = agent.get("provider")
        if provider not in PLATFORMS:
            raise InstallerError(
                "Existing orchestrator.json agent.provider is missing or unsupported "
                f"({provider!r}); expected 'cursor' or 'codex'. {migration_tail}"
            )
        return cast(str, provider)
    if has_legacy_cursor_command:
        command = data["cursor_command"]
        if (
            not isinstance(command, list)
            or not command
            or not all(isinstance(item, str) and item for item in command)
        ):
            raise InstallerError(
                "Existing orchestrator.json has an invalid legacy cursor_command and "
                f"cannot be classified safely as cursor. {migration_tail}"
            )
        return "cursor"
    raise InstallerError(
        "Existing orchestrator.json has neither a recognizable agent.provider nor a "
        "valid legacy cursor_command, so the configured provider cannot be classified "
        f"safely. {migration_tail}"
    )


def assert_provider_compatible(target_root: Path, requested: str) -> None:
    """Reject an in-place Cursor/Codex switch before any filesystem mutation."""
    existing = resolve_existing_provider(target_root, requested=requested)
    if existing is None or existing == requested:
        return
    raise InstallerError(
        f"Configured provider is {existing}, but --platform {requested} was "
        "requested. A provider switch in an already-provisioned repository must be "
        "reviewed and migrated manually; the installer will not perform an in-place "
        "Cursor/Codex switch."
    )


def validate_environment(
    *,
    source_root: Path,
    target_root: Path,
    components: frozenset[str],
    platform: str,
    repair_rounds: int,
    allow_non_git: bool,
    configure_python: bool,
    profile: str,
) -> None:
    """Validate all non-interactive preconditions before planning writes."""
    if os.name == "nt":
        raise InstallerError(
            "Native Windows is not supported. Use Linux, macOS, or Windows through WSL."
        )
    if repair_rounds < 0:
        raise InstallerError("--repair-rounds must be zero or greater.")
    if not source_root.is_dir() or not target_root.is_dir():
        raise InstallerError("Source and target repository directories must exist.")
    source_resolved = source_root.resolve()
    target_resolved = target_root.resolve()
    if source_resolved == target_resolved:
        raise InstallerError(
            "The modular existing-repository installer cannot target its own source "
            "repository. The distribution repo is already provisioned."
        )
    if source_resolved in target_resolved.parents:
        raise InstallerError(
            "Target repository must not be nested inside the distribution repository."
        )
    if target_resolved in source_resolved.parents:
        raise InstallerError(
            "Distribution repository must not be nested inside the target repository."
        )
    is_git = target_has_git(target_root)
    if platform == "codex" and not is_git:
        raise InstallerError(
            "Codex installation requires a Git-initialized target. Run `git init` in "
            "the target repository first. Both Codex Exec and the installed "
            "repository hooks require Git; --allow-non-git does not apply to Codex."
        )
    if not allow_non_git and not is_git:
        raise InstallerError(
            "Target has no .git file or directory; pass --allow-non-git deliberately."
        )
    opposite = ".codex" if platform == "cursor" else ".cursor"
    if (target_root / opposite).exists():
        raise InstallerError(
            f"Target already contains {opposite}. One repository may materialize only "
            "one supported platform; remove or migrate it deliberately first."
        )
    assert_provider_compatible(target_root, platform)
    if configure_python and profile != "python":
        raise InstallerError("--configure-python requires --profile python.")
    if configure_python and "harness" not in components:
        raise InstallerError("--configure-python requires the harness component.")


def copy_roots_for(
    source_root: Path, components: frozenset[str]
) -> tuple[CopyRoot, ...]:
    """Return exact namespaced component roots; never manage all of `.tools`."""
    roots: list[CopyRoot] = []
    if "harness" in components:
        roots.append(
            CopyRoot(
                source=source_root / ".tools/agent-harness",
                relative_target=HARNESS_ROOT,
                kind=RootKind.REPLACEABLE,
                exclude_names=frozenset({"templates", "__pycache__"}),
            )
        )
    if "orchestrator" in components:
        roots.extend(
            [
                CopyRoot(
                    source=source_root / ".tools/work-package-orchestrator",
                    relative_target=ORCHESTRATOR_ROOT,
                    kind=RootKind.REPLACEABLE,
                    exclude_names=frozenset(
                        {
                            ".mypy_cache",
                            ".pytest_cache",
                            ".ruff_cache",
                            ".venv",
                            "__pycache__",
                        }
                    ),
                ),
                CopyRoot(
                    source=source_root / ".agent-state",
                    relative_target=Path(".agent-state"),
                    kind=RootKind.SEED,
                ),
                CopyRoot(
                    source=source_root / "docs/source",
                    relative_target=Path("docs/source"),
                    kind=RootKind.SEED,
                ),
                CopyRoot(
                    source=source_root / "docs/architecture",
                    relative_target=Path("docs/architecture"),
                    kind=RootKind.SEED,
                ),
                CopyRoot(
                    source=source_root / "docs/work-packages",
                    relative_target=Path("docs/work-packages"),
                    kind=RootKind.SEED,
                ),
                CopyRoot(
                    source=source_root / "import_chatgpt_bundle.py",
                    relative_target=Path("import_chatgpt_bundle.py"),
                    kind=RootKind.REPLACEABLE,
                ),
                CopyRoot(
                    source=source_root / "import_agent_bundle.py",
                    relative_target=Path("import_agent_bundle.py"),
                    kind=RootKind.REPLACEABLE,
                ),
            ]
        )
    roots.append(
        CopyRoot(
            source=source_root / "docs/guides/agent-harness-existing-repository.md",
            relative_target=Path("docs/guides/agent-harness-existing-repository.md"),
            kind=RootKind.REPLACEABLE,
        )
    )
    missing = [root.source for root in roots if not root.source.exists()]
    if missing:
        raise InstallerError(f"Distribution payload is incomplete: {missing}")
    return tuple(roots)


def assert_safe_target_write(target_root: Path, candidate: Path) -> None:
    """Reject a write path with a symlink at any repository-relative component."""
    root = Path(os.path.abspath(target_root))
    absolute = Path(os.path.abspath(candidate))
    try:
        relative = absolute.relative_to(root)
    except ValueError as error:
        raise InstallerError(
            f"Managed target path is outside the repository: {candidate}"
        ) from error

    current = root
    for part in relative.parts:
        current /= part
        if current.is_symlink():
            raise InstallerError(
                f"Managed target path contains a symbolic-link component: {current}"
            )


def validate_managed_targets(
    target_root: Path,
    roots: Sequence[CopyRoot],
    *,
    platform: str,
    harness_available: bool,
    components: frozenset[str],
) -> None:
    """Reject every explicit write target that could escape through a symlink."""
    candidates = [target_root / root.relative_target for root in roots]
    candidates.append(target_root / "AGENTS.md")
    candidates.append(target_root / ".gitignore")
    if harness_available:
        platform_root = target_root / f".{platform}"
        candidates.extend(
            [
                target_root / ".tools/agent-harness/config/harness.json",
                platform_root,
                platform_root / "hooks.json",
            ]
        )
        if platform == "codex":
            candidates.extend(
                [
                    platform_root / "config.toml",
                    platform_root / "rules/git.rules",
                ]
            )
    if "orchestrator" in components:
        candidates.append(
            target_root / ".tools/work-package-orchestrator/config/orchestrator.json"
        )
    for candidate in candidates:
        assert_safe_target_write(target_root, candidate)


def prompt_conflict(
    path: Path,
    *,
    seed: bool = False,
    input_fn: Callable[[str], str] = input,
) -> ConflictAction:
    """Ask for one component-root conflict decision."""
    print(f"\nManaged path already exists: {path.as_posix()}")
    print("  [M] Merge missing descendants; keep every existing file unchanged")
    if seed:
        print("  [A] Abort before changing anything")
        print(
            "  (Overwrite is unavailable for project/state seed roots; "
            "existing files stay byte-identical.)"
        )
        mapping = {
            "m": ConflictAction.MERGE,
            "merge": ConflictAction.MERGE,
            "a": ConflictAction.ABORT,
            "abort": ConflictAction.ABORT,
        }
        prompt = "Choose M/A: "
        hint = "Please enter M or A."
    else:
        print("  [O] Overwrite exactly this managed root")
        print("  [A] Abort before changing anything")
        mapping = {
            "m": ConflictAction.MERGE,
            "merge": ConflictAction.MERGE,
            "o": ConflictAction.OVERWRITE,
            "overwrite": ConflictAction.OVERWRITE,
            "a": ConflictAction.ABORT,
            "abort": ConflictAction.ABORT,
        }
        prompt = "Choose M/O/A: "
        hint = "Please enter M, O, or A."
    while True:
        value = input_fn(prompt).strip().lower()
        if value in mapping:
            return mapping[value]
        print(hint)


def choose_actions(
    roots: Sequence[CopyRoot],
    target_root: Path,
    policy: str,
    *,
    input_fn: Callable[[str], str] = input,
) -> dict[Path, ConflictAction]:
    """Resolve every component conflict before performing any write."""
    decisions: dict[Path, ConflictAction] = {}
    fixed = None if policy == "ask" else ConflictAction(policy)
    for root in roots:
        target = target_root / root.relative_target
        if not os.path.lexists(target):
            continue
        if root.kind is RootKind.SEED:
            if fixed is ConflictAction.ABORT:
                raise UserAbort(
                    f"Aborted at {root.relative_target.as_posix()}; no files changed."
                )
            if fixed is not None:
                # Global overwrite is treated as a safe seed/merge for project/state.
                decisions[root.relative_target] = ConflictAction.MERGE
                continue
            action = prompt_conflict(root.relative_target, seed=True, input_fn=input_fn)
        else:
            action = fixed or prompt_conflict(
                root.relative_target, seed=False, input_fn=input_fn
            )
        if action is ConflictAction.ABORT:
            raise UserAbort(
                f"Aborted at {root.relative_target.as_posix()}; no files changed."
            )
        if root.kind is RootKind.SEED and action is ConflictAction.OVERWRITE:
            action = ConflictAction.MERGE
        decisions[root.relative_target] = action
    return decisions


def effective_root_action(
    root: CopyRoot, decisions: dict[Path, ConflictAction]
) -> ConflictAction | None:
    """Return the apply-time action, never allowing overwrite on seed roots."""
    action = decisions.get(root.relative_target)
    if root.kind is RootKind.SEED and action is ConflictAction.OVERWRITE:
        return ConflictAction.MERGE
    return action


def resolve_config_disposition(
    *,
    target_root: Path,
    root_relative: Path,
    config_relative: Path,
    decisions: dict[Path, ConflictAction],
    component_selected: bool,
    preserve_details: str = "existing config unchanged under merge",
) -> ConfigDisposition | None:
    """Decide whether an active config will be written or left untouched."""
    if not component_selected:
        return None
    root_existed = os.path.lexists(target_root / root_relative)
    config_existed = (target_root / config_relative).is_file()
    root_action = decisions.get(root_relative)
    if not root_existed:
        return ConfigDisposition(
            configure=True,
            action="CONFIGURE",
            path=config_relative,
            details="new managed root; write and configure active config",
        )
    if root_action is ConflictAction.OVERWRITE:
        return ConfigDisposition(
            configure=True,
            action="CONFIGURE",
            path=config_relative,
            details="overwrite versioned tooling root; rewrite active config",
        )
    if not config_existed:
        return ConfigDisposition(
            configure=True,
            action="CONFIGURE",
            path=config_relative,
            details="missing config under merge; add and configure",
        )
    return ConfigDisposition(
        configure=False,
        action="PRESERVE",
        path=config_relative,
        details=preserve_details,
    )


def legacy_cursor_orchestrator_config(target_root: Path) -> bool:
    """Return whether the active orchestrator config is a legacy Cursor v1 file."""
    path = target_root / ORCHESTRATOR_CONFIG
    if not path.is_file():
        return False
    try:
        raw: object = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False
    if not isinstance(raw, dict):
        return False
    data = cast(dict[str, Any], raw)
    return "cursor_command" in data and "agent" not in data


def resolve_harness_config_disposition(
    target_root: Path,
    decisions: dict[Path, ConflictAction],
    components: frozenset[str],
) -> ConfigDisposition | None:
    """Return the harness config disposition for the selected components."""
    return resolve_config_disposition(
        target_root=target_root,
        root_relative=HARNESS_ROOT,
        config_relative=HARNESS_CONFIG,
        decisions=decisions,
        component_selected="harness" in components,
    )


def resolve_orchestrator_config_disposition(
    target_root: Path,
    decisions: dict[Path, ConflictAction],
    components: frozenset[str],
) -> ConfigDisposition | None:
    """Return the orchestrator config disposition for the selected components."""
    preserve = (
        "existing legacy Cursor config unchanged under merge"
        if legacy_cursor_orchestrator_config(target_root)
        else "existing config unchanged under merge"
    )
    return resolve_config_disposition(
        target_root=target_root,
        root_relative=ORCHESTRATOR_ROOT,
        config_relative=ORCHESTRATOR_CONFIG,
        decisions=decisions,
        component_selected="orchestrator" in components,
        preserve_details=preserve,
    )


def will_materialize_python_profile(
    *,
    profile: str,
    components: frozenset[str],
    harness_disposition: ConfigDisposition | None,
) -> bool:
    """Return whether this install will rewrite harness quality-gate commands."""
    return (
        profile == "python"
        and "harness" in components
        and harness_disposition is not None
        and harness_disposition.configure
    )


def assert_python_profile_preconditions(
    target_root: Path,
    *,
    configure_python: bool,
) -> None:
    """Reject Python-profile materialization when uv project roots are missing."""
    pyproject = target_root / "pyproject.toml"
    lockfile = target_root / "uv.lock"
    remediation = (
        "Either install with --profile generic and configure real deterministic "
        "commands later, or initialize the repository's root uv project tooling "
        "(including a lockfile) before using --profile python."
    )
    if not pyproject.is_file():
        raise InstallerError(
            "--profile python requires a root pyproject.toml when the harness "
            f"config will be written. {remediation}"
        )
    if not configure_python and not lockfile.is_file():
        raise InstallerError(
            "--profile python requires a root uv.lock when the harness config "
            "will be written without --configure-python. "
            f"{remediation}"
        )


def iter_source_entries(root: CopyRoot) -> Iterable[tuple[Path, Path]]:
    """Yield source entries and paths relative to the managed root."""
    if root.source.is_file() or root.source.is_symlink():
        yield root.source, Path(".")
        return
    for path in sorted(root.source.rglob("*")):
        relative = path.relative_to(root.source)
        if any(part in root.exclude_names for part in relative.parts):
            continue
        yield path, relative


def build_plan(
    roots: Sequence[CopyRoot],
    target_root: Path,
    decisions: dict[Path, ConflictAction],
    platform: str,
    components: frozenset[str],
    *,
    harness_disposition: ConfigDisposition | None = None,
    orchestrator_disposition: ConfigDisposition | None = None,
    configure_python: bool = False,
    profile: str = "generic",
) -> list[PlanItem]:
    """Build a human-readable exact copy and generated-file plan."""
    plan: list[PlanItem] = []
    for root in roots:
        target = target_root / root.relative_target
        action = effective_root_action(root, decisions)
        if not os.path.lexists(target):
            label = "SEED" if root.kind is RootKind.SEED else "COPY"
            detail = (
                "new project/state skeleton"
                if root.kind is RootKind.SEED
                else "new managed root"
            )
            plan.append(PlanItem(label, root.relative_target, detail))
        elif action is ConflictAction.OVERWRITE and root.kind is RootKind.REPLACEABLE:
            plan.append(
                PlanItem("OVERWRITE", root.relative_target, "replace managed root")
            )
        else:
            for source, relative in iter_source_entries(root):
                if source.is_dir():
                    continue
                destination = target if relative == Path(".") else target / relative
                shown = (
                    root.relative_target
                    if relative == Path(".")
                    else root.relative_target / relative
                )
                exists = os.path.lexists(destination)
                if root.kind is RootKind.SEED:
                    plan.append(
                        PlanItem(
                            "KEEP" if exists else "ADD",
                            shown,
                            (
                                "existing project/state file preserved"
                                if exists
                                else "missing skeleton file"
                            ),
                        )
                    )
                else:
                    plan.append(
                        PlanItem(
                            "KEEP" if exists else "ADD",
                            shown,
                            "existing file unchanged" if exists else "missing file",
                        )
                    )

    harness_available = harness_available_after_install(target_root, components)
    plan.append(
        PlanItem(
            "UPDATE",
            Path("AGENTS.md"),
            "upsert managed agent-tooling policy block",
        )
    )
    plan.append(
        PlanItem(
            "UPDATE",
            Path(".gitignore"),
            "upsert generated-state and bundle-handoff ignore block",
        )
    )
    if harness_available:
        plan.append(
            PlanItem(
                "MATERIALIZE",
                Path(f".{platform}"),
                f"selected {platform} platform only",
            )
        )
    if harness_disposition is not None:
        plan.append(
            PlanItem(
                harness_disposition.action,
                harness_disposition.path,
                harness_disposition.details,
            )
        )
        if will_materialize_python_profile(
            profile=profile,
            components=components,
            harness_disposition=harness_disposition,
        ):
            if configure_python:
                plan.append(
                    PlanItem(
                        "PYTHON",
                        Path("pyproject.toml"),
                        "opt-in uv add --dev and missing tool sections",
                    )
                )
            else:
                plan.append(
                    PlanItem(
                        "PYTHON",
                        HARNESS_CONFIG,
                        "materialize uv run --frozen --no-sync quality-gate commands",
                    )
                )
        elif (
            configure_python
            and "harness" in components
            and not harness_disposition.configure
        ):
            plan.append(
                PlanItem(
                    "SKIP",
                    Path("pyproject.toml"),
                    "--configure-python ignored; existing harness config preserved",
                )
            )
        elif (
            profile == "python"
            and "harness" in components
            and not (harness_disposition.configure)
        ):
            plan.append(
                PlanItem(
                    "SKIP",
                    HARNESS_CONFIG,
                    "--profile python unused; existing harness config preserved",
                )
            )
    if orchestrator_disposition is not None:
        gate_state = "enabled" if harness_available else "disabled (no harness present)"
        details = orchestrator_disposition.details
        if orchestrator_disposition.configure:
            details = f"{details}; provider={platform}; global gate={gate_state}"
        plan.append(
            PlanItem(
                orchestrator_disposition.action,
                orchestrator_disposition.path,
                details,
            )
        )
    return plan


def print_plan(plan: Sequence[PlanItem]) -> None:
    """Print reviewed installation actions."""
    print("\nInstallation plan")
    print("=================")
    for item in plan:
        print(f"{item.action:11} {item.path.as_posix()} — {item.details}")


def prompt_yes_no(prompt: str, *, input_fn: Callable[[str], str] = input) -> bool:
    """Return a conservative yes/no decision."""
    return input_fn(prompt + " [y/N] ").strip().lower() in {"y", "yes"}


def remove_path(path: Path) -> None:
    """Remove a file, symlink, or directory without following symlinks."""
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def copy_filtered_tree(source: Path, target: Path, excluded: frozenset[str]) -> None:
    """Copy one managed root while excluding generated/distribution-only names."""
    if source.is_file() or source.is_symlink():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target, follow_symlinks=False)
        return
    target.mkdir(parents=True, exist_ok=True)
    for path in sorted(source.rglob("*")):
        relative = path.relative_to(source)
        if any(part in excluded for part in relative.parts):
            continue
        destination = target / relative
        if path.is_dir() and not path.is_symlink():
            destination.mkdir(parents=True, exist_ok=True)
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination, follow_symlinks=False)


def merge_missing(source: Path, target: Path, excluded: frozenset[str]) -> None:
    """Copy only missing entries without following target-side symlinks."""

    def visit(source_entry: Path, target_entry: Path, relative: Path) -> None:
        if any(part in excluded for part in relative.parts):
            return
        if source_entry.is_symlink() or source_entry.is_file():
            if not os.path.lexists(target_entry):
                target_entry.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_entry, target_entry, follow_symlinks=False)
            return
        if not source_entry.is_dir():
            return
        if os.path.lexists(target_entry):
            if target_entry.is_symlink() or not target_entry.is_dir():
                # An existing non-directory or symlink blocks the whole source subtree.
                return
        else:
            target_entry.mkdir(parents=True, exist_ok=True)
        for child in sorted(source_entry.iterdir(), key=lambda item: item.name):
            visit(child, target_entry / child.name, relative / child.name)

    visit(source, target, Path("."))


def upsert_block(path: Path, begin: str, end: str, block: str) -> None:
    """Atomically append or replace one marked text block."""
    existing = path.read_text(encoding="utf-8") if path.is_file() else ""
    start = existing.find(begin)
    finish = existing.find(end)
    if (start == -1) != (finish == -1):
        raise InstallerError(f"Malformed managed block in {path}")
    if start != -1 and finish < start:
        raise InstallerError(f"Malformed managed block ordering in {path}")
    if start == -1:
        separator = "" if not existing or existing.endswith("\n\n") else "\n"
        updated = existing + separator + block
    else:
        finish += len(end)
        updated = existing[:start] + block.rstrip("\n") + existing[finish:]
        if not updated.endswith("\n"):
            updated += "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(updated, encoding="utf-8")
    temporary.replace(path)


def is_managed_harness_hook(value: object) -> bool:
    """Return whether a hook definition belongs to this namespaced harness."""
    try:
        serialized = json.dumps(value, sort_keys=True)
    except (TypeError, ValueError):
        return False
    return "agent-harness/harness.py" in serialized


def merge_hooks(
    existing: dict[str, Any],
    addition: dict[str, Any],
    *,
    platform: str,
) -> dict[str, Any]:
    """Merge hooks idempotently with platform-specific top-level schema rules."""
    if platform not in PLATFORMS:
        raise InstallerError(f"Unsupported platform for hook merge: {platform}")
    output = dict(existing)
    if platform == "cursor":
        output.setdefault("version", addition.get("version", 1))
    else:
        # Codex rejects unknown top-level fields such as Cursor's ``version``.
        # Strip only the obsolete exact ``version: 1`` left by earlier installers.
        if output.get("version") == 1:
            del output["version"]
    if "description" in addition and "description" not in output:
        output["description"] = addition["description"]
    raw_existing_hooks = output.setdefault("hooks", {})
    raw_add_hooks = addition.get("hooks", {})
    if not isinstance(raw_existing_hooks, dict) or not isinstance(raw_add_hooks, dict):
        raise InstallerError(
            "Existing or template hooks.json has invalid hooks object."
        )
    existing_hooks = cast(dict[str, Any], raw_existing_hooks)
    for event, raw_handlers in raw_add_hooks.items():
        if not isinstance(raw_handlers, list):
            raise InstallerError("Template hook handlers must be arrays.")
        current = existing_hooks.setdefault(event, [])
        if not isinstance(current, list):
            raise InstallerError(f"Existing hooks.{event} must be an array.")
        if any(is_managed_harness_hook(item) for item in raw_handlers):
            current[:] = [item for item in current if not is_managed_harness_hook(item)]
        fingerprints = {json.dumps(item, sort_keys=True) for item in current}
        for handler in raw_handlers:
            fingerprint = json.dumps(handler, sort_keys=True)
            if fingerprint not in fingerprints:
                current.append(handler)
                fingerprints.add(fingerprint)
    return output


def materialize_platform(source_root: Path, target_root: Path, platform: str) -> None:
    """Install only the selected platform's project-local configuration."""
    template_root = (
        source_root / f".tools/agent-harness/templates/{platform}/.{platform}"
    )
    target_platform = target_root / f".{platform}"
    if not template_root.is_dir():
        raise InstallerError(f"Missing platform template: {template_root}")
    assert_safe_target_write(target_root, target_platform)
    assert_safe_target_write(target_root, target_platform / "hooks.json")
    if platform == "codex":
        assert_safe_target_write(target_root, target_platform / "config.toml")
        assert_safe_target_write(target_root, target_platform / "rules/git.rules")
    target_platform.mkdir(parents=True, exist_ok=True)

    template_hooks = cast(
        dict[str, Any],
        json.loads((template_root / "hooks.json").read_text(encoding="utf-8")),
    )
    target_hooks_path = target_platform / "hooks.json"
    existing_hooks: dict[str, Any] = {}
    if target_hooks_path.is_file():
        raw_existing: object = json.loads(target_hooks_path.read_text(encoding="utf-8"))
        if not isinstance(raw_existing, dict):
            raise InstallerError(f"Expected JSON object in {target_hooks_path}")
        existing_hooks = cast(dict[str, Any], raw_existing)
    merged = merge_hooks(existing_hooks, template_hooks, platform=platform)
    target_hooks_path.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")

    if platform == "codex":
        rules_source = template_root / "rules/git.rules"
        rules_target = target_platform / "rules/git.rules"
        rules_target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(rules_source, rules_target)
        config_source = template_root / "config.toml"
        config_target = target_platform / "config.toml"
        if not config_target.exists():
            shutil.copy2(config_source, config_target)


def python_profile_commands(target_root: Path) -> list[str]:
    """Create deterministic uv commands without changing application configuration."""
    mypy_target = "src" if (target_root / "src").is_dir() else "."
    commands = [
        "uv run --frozen --no-sync ruff format --check .",
        "uv run --frozen --no-sync ruff check .",
        f"uv run --frozen --no-sync mypy {mypy_target}",
    ]
    if (target_root / "tests").is_dir():
        commands.append("uv run --frozen --no-sync pytest -q")
    return commands


def configure_harness(target_root: Path, *, profile: str, repair_rounds: int) -> None:
    """Set repository-global profile and repair limit in one source of truth."""
    path = target_root / ".tools/agent-harness/config/harness.json"
    data = cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))
    repair = cast(dict[str, Any], data.setdefault("repair", {}))
    quality = cast(dict[str, Any], data.setdefault("quality_gate", {}))
    repair["max_rounds"] = repair_rounds
    if profile == "python":
        quality["enabled"] = True
        quality["commands"] = python_profile_commands(target_root)
    else:
        quality["enabled"] = False
        quality["commands"] = []
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def configure_orchestrator_provider(
    target_root: Path, platform: str, *, global_gate_enabled: bool
) -> None:
    """Write the selected provider into the neutral v2 orchestrator config."""
    config_dir = target_root / ".tools/work-package-orchestrator/config"
    target = config_dir / "orchestrator.json"
    if platform == "codex":
        source = config_dir / "orchestrator.codex.example.json"
        data = cast(dict[str, Any], json.loads(source.read_text(encoding="utf-8")))
    else:
        data = cast(dict[str, Any], json.loads(target.read_text(encoding="utf-8")))
        agent = cast(dict[str, Any], data.setdefault("agent", {}))
        agent.update(
            {
                "provider": "cursor",
                "command": [
                    "agent",
                    "--print",
                    "--force",
                    "--trust",
                    "--model",
                    "auto",
                ],
                "prompt_via_stdin": False,
            }
        )
    gate = cast(dict[str, Any], data.setdefault("global_gate", {}))
    gate["enabled"] = global_gate_enabled
    target.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def append_missing_python_tool_sections(pyproject: Path) -> None:
    """Add conservative defaults only when complete tool sections are absent."""
    text = pyproject.read_text(encoding="utf-8")
    parsed = tomllib.loads(text)
    tool = parsed.get("tool", {})
    if not isinstance(tool, dict):
        raise InstallerError("pyproject.toml [tool] must be a table.")
    additions: list[str] = []
    if "ruff" not in tool:
        additions.append(
            "[tool.ruff]\nline-length = 100\n\n"
            "[tool.ruff.lint]\n"
            'select = ["E4", "E7", "E9", "F", "I", "UP", '
            '"B", "SIM", "RUF"]\n'
        )
    if "mypy" not in tool:
        additions.append(
            "[tool.mypy]\n"
            "strict = true\n"
            "show_error_codes = true\n"
            "warn_unreachable = true\n"
        )
    if additions:
        separator = "\n" if text.endswith("\n") else "\n\n"
        pyproject.write_text(
            text + separator + "\n\n".join(additions) + "\n", encoding="utf-8"
        )


def configure_python_project(target_root: Path, *, dry_run: bool) -> None:
    """Explicitly mutate Python tooling through uv with rollback on failure."""
    pyproject = target_root / "pyproject.toml"
    if not pyproject.is_file():
        raise InstallerError("--configure-python requires target pyproject.toml.")
    command = ["uv", "add", "--dev", "ruff", "mypy", "pytest"]
    if dry_run:
        print("PYTHON     " + " ".join(command))
        print("PYTHON     append missing [tool.ruff] and [tool.mypy] sections only")
        return

    lockfile = target_root / "uv.lock"
    original_pyproject = pyproject.read_bytes()
    original_lock = lockfile.read_bytes() if lockfile.is_file() else None
    try:
        subprocess.run(command, cwd=target_root, check=True)
        append_missing_python_tool_sections(pyproject)
    except (OSError, subprocess.CalledProcessError, tomllib.TOMLDecodeError) as error:
        pyproject.write_bytes(original_pyproject)
        if original_lock is None:
            if lockfile.exists():
                lockfile.unlink()
        else:
            lockfile.write_bytes(original_lock)
        raise InstallerError(
            f"Python configuration failed and was rolled back: {error}"
        ) from error


def snapshot_paths(paths: Sequence[Path], backup_root: Path) -> list[PathSnapshot]:
    """Create restorable snapshots for every path that may be changed."""
    snapshots: list[PathSnapshot] = []
    seen: set[Path] = set()
    for index, raw_path in enumerate(paths):
        path = Path(os.path.abspath(raw_path))
        if path in seen:
            continue
        seen.add(path)
        if not os.path.lexists(path):
            snapshots.append(PathSnapshot(path=path, existed=False, backup=None))
            continue
        backup = backup_root / f"snapshot-{index:03d}"
        if path.is_dir() and not path.is_symlink():
            shutil.copytree(path, backup, symlinks=True)
        else:
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup, follow_symlinks=False)
        snapshots.append(PathSnapshot(path=path, existed=True, backup=backup))
    return snapshots


def restore_snapshots(snapshots: Sequence[PathSnapshot]) -> list[str]:
    """Restore snapshots in reverse order and return any rollback errors."""
    errors: list[str] = []
    for snapshot in reversed(snapshots):
        try:
            if os.path.lexists(snapshot.path):
                remove_path(snapshot.path)
            if snapshot.existed:
                if snapshot.backup is None:
                    raise InstallerError(
                        f"Missing backup for existing path: {snapshot.path}"
                    )
                if snapshot.backup.is_dir() and not snapshot.backup.is_symlink():
                    shutil.copytree(snapshot.backup, snapshot.path, symlinks=True)
                else:
                    snapshot.path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(snapshot.backup, snapshot.path, follow_symlinks=False)
        except (OSError, InstallerError) as error:
            errors.append(f"{snapshot.path}: {error}")
    return errors


def apply_installation(
    *,
    source_root: Path,
    target_root: Path,
    roots: Sequence[CopyRoot],
    decisions: dict[Path, ConflictAction],
    platform: str,
    components: frozenset[str],
    profile: str,
    repair_rounds: int,
    configure_python: bool = False,
    harness_disposition: ConfigDisposition | None = None,
    orchestrator_disposition: ConfigDisposition | None = None,
) -> None:
    """Apply the reviewed plan transactionally, restoring all paths on failure."""
    harness_available = harness_available_after_install(target_root, components)
    if harness_disposition is None:
        harness_disposition = resolve_harness_config_disposition(
            target_root, decisions, components
        )
    if orchestrator_disposition is None:
        orchestrator_disposition = resolve_orchestrator_config_disposition(
            target_root, decisions, components
        )
    run_configure_python = bool(
        configure_python
        and harness_disposition is not None
        and harness_disposition.configure
    )
    mutable_paths = [target_root / root.relative_target for root in roots]
    mutable_paths.extend([target_root / "AGENTS.md", target_root / ".gitignore"])
    if harness_available:
        mutable_paths.append(target_root / f".{platform}")
    if run_configure_python:
        mutable_paths.extend([target_root / "pyproject.toml", target_root / "uv.lock"])

    with tempfile.TemporaryDirectory(prefix="agent-tooling-backup-") as raw_backup:
        backup_root = Path(raw_backup)
        snapshots = snapshot_paths(mutable_paths, backup_root)
        try:
            for root in roots:
                target = target_root / root.relative_target
                action = effective_root_action(root, decisions)
                replace = (
                    action is ConflictAction.OVERWRITE
                    and root.kind is RootKind.REPLACEABLE
                    and os.path.lexists(target)
                )
                if replace:
                    remove_path(target)
                if not os.path.lexists(target) or replace:
                    copy_filtered_tree(root.source, target, root.exclude_names)
                else:
                    merge_missing(root.source, target, root.exclude_names)

            upsert_block(
                target_root / "AGENTS.md",
                AGENTS_BEGIN,
                AGENTS_END,
                render_agents_block(harness_available=harness_available),
            )
            upsert_block(
                target_root / ".gitignore",
                GITIGNORE_BEGIN,
                GITIGNORE_END,
                render_gitignore_block(
                    harness_available=harness_available,
                    orchestrator_installed="orchestrator" in components,
                ),
            )
            if harness_available:
                materialize_platform(source_root, target_root, platform)
            if harness_disposition is not None and harness_disposition.configure:
                configure_harness(
                    target_root, profile=profile, repair_rounds=repair_rounds
                )
            if (
                orchestrator_disposition is not None
                and orchestrator_disposition.configure
            ):
                configure_orchestrator_provider(
                    target_root,
                    platform,
                    global_gate_enabled=harness_available,
                )
            if run_configure_python:
                configure_python_project(target_root, dry_run=False)
        except BaseException as error:
            rollback_errors = restore_snapshots(snapshots)
            if rollback_errors:
                details = "; ".join(rollback_errors)
                raise InstallerError(
                    f"Installation failed ({error}); rollback was incomplete: {details}"
                ) from error
            raise


def main(argv: Sequence[str] | None = None) -> int:
    """Install selected components."""
    args = parse_args(argv)
    try:
        components = parse_components(args.components)
        source_root = source_root_from_script()
        target_root = args.target.expanduser().resolve()
        validate_environment(
            source_root=source_root,
            target_root=target_root,
            components=components,
            platform=args.platform,
            repair_rounds=args.repair_rounds,
            allow_non_git=args.allow_non_git,
            configure_python=args.configure_python,
            profile=args.profile,
        )
        roots = copy_roots_for(source_root, components)
        harness_available = harness_available_after_install(target_root, components)
        validate_managed_targets(
            target_root,
            roots,
            platform=args.platform,
            harness_available=harness_available,
            components=components,
        )
        decisions = choose_actions(roots, target_root, args.on_conflict)
        harness_disposition = resolve_harness_config_disposition(
            target_root, decisions, components
        )
        orchestrator_disposition = resolve_orchestrator_config_disposition(
            target_root, decisions, components
        )
        materialize_python = will_materialize_python_profile(
            profile=args.profile,
            components=components,
            harness_disposition=harness_disposition,
        )
        if materialize_python:
            assert_python_profile_preconditions(
                target_root, configure_python=args.configure_python
            )
        run_configure_python = bool(
            args.configure_python
            and harness_disposition is not None
            and harness_disposition.configure
        )
        plan = build_plan(
            roots,
            target_root,
            decisions,
            args.platform,
            components,
            harness_disposition=harness_disposition,
            orchestrator_disposition=orchestrator_disposition,
            configure_python=args.configure_python,
            profile=args.profile,
        )
        print_plan(plan)
        if run_configure_python:
            configure_python_project(target_root, dry_run=True)
        if args.dry_run:
            print("\nDry run only; no files changed.")
            return 0
        if not args.yes and not prompt_yes_no("Apply this complete plan?"):
            raise UserAbort("Installation cancelled; no files changed.")
        apply_installation(
            source_root=source_root,
            target_root=target_root,
            roots=roots,
            decisions=decisions,
            platform=args.platform,
            components=components,
            profile=args.profile,
            repair_rounds=args.repair_rounds,
            configure_python=args.configure_python,
            harness_disposition=harness_disposition,
            orchestrator_disposition=orchestrator_disposition,
        )
        print("\nInstallation completed.")
        print(f"Platform: {args.platform}")
        print(f"Components: {', '.join(sorted(components))}")
        if harness_disposition is not None and harness_disposition.configure:
            print(f"Automatic repair rounds: {args.repair_rounds}")
            print(f"Quality-gate profile applied: {args.profile}")
        elif harness_disposition is not None:
            print(
                "Existing harness config preserved unchanged "
                f"({HARNESS_CONFIG.as_posix()})."
            )
        elif harness_available:
            print("Automatic repair rounds: unchanged in the existing harness")
        else:
            print("Global harness gate: disabled (orchestrator-only installation)")
        if (
            orchestrator_disposition is not None
            and not orchestrator_disposition.configure
        ):
            print(
                "Existing orchestrator config preserved unchanged "
                f"({ORCHESTRATOR_CONFIG.as_posix()})."
            )
            if legacy_cursor_orchestrator_config(target_root):
                print("Legacy Cursor orchestrator.json was left byte-identical.")
        if args.configure_python and not run_configure_python:
            print(
                "--configure-python skipped because the existing harness config "
                "was preserved."
            )
        if args.platform == "codex" and harness_available:
            print("Review and trust the project hooks with `/hooks` before first use.")
        return 0
    except (InstallerError, json.JSONDecodeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
