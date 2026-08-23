# Shared Cursor/Codex Agent Harness

This namespaced harness supplies three deterministic repository controls without adding a
runtime dependency to the application:

1. a repository-global quality gate;
2. a Git mutation policy;
3. bounded automatic repair after a failing stop gate.

It supports **Linux, macOS, and WSL only**. Native Windows and PowerShell execution are not
supported.

## Architecture

The policy implementation is shared:

```text
.tools/agent-harness/harness.py
├── quality-gate command runner
├── conservative shell/Git classifier
├── repair-round accounting
└── Cursor/Codex output adapters
```

Only the protocol files differ:

```text
Cursor repo: .cursor/hooks.json
Codex repo:  .codex/hooks.json + .codex/rules/git.rules
```

A target repository contains exactly one of those platform roots. Distribution templates
are excluded when the modular installer copies the harness into a target repository.

## Hook bootstrap

Platform hooks run **before** `uv sync` and before any application or orchestrator virtual
environment exists. The hook path is therefore **stdlib-only**: `.tools/agent-harness/harness.py`
imports nothing outside the Python standard library.

Hook commands deliberately invoke unpinned `python3` from the platform `PATH`:

```text
python3 .tools/agent-harness/harness.py hook --platform cursor --event before-shell-execution
```

That interpreter is whatever Cursor or Codex resolves on the host. It is often older than
the Python 3.12 orchestrator environment and is not a virtualenv. The harness must import
and handle hook events on that interpreter; it must not assume `uv`, `.venv`, or Python
3.12 are already available.

Prove the pre-uv hook path with the same `python3` the platform will use:

```bash
python3 .tools/work-package-orchestrator/tests/test_hook_bootstrap.py
```

Only after that smoke test should the namespaced orchestrator environment be created
from the shipped lockfile:

```bash
uv sync \
  --project .tools/work-package-orchestrator \
  --python 3.12 \
  --dev \
  --locked
```

`--locked` installs the exact versions in `.tools/work-package-orchestrator/uv.lock` and
exits if that lockfile does not match `pyproject.toml`. Check consistency without writing:

```bash
uv lock --check --project .tools/work-package-orchestrator
```

## Repository-global configuration

The single source of truth is:

```text
.tools/agent-harness/config/harness.json
```

The important setting is:

```json
{
  "repair": {
    "max_rounds": 1
  }
}
```

`max_rounds` is the **maximum number of automatic agent repair follow-ups after the initial
failing quality gate**:

| Value | Behavior |
|---:|---|
| `0` | no automatic repair; stop after the first failing gate |
| `1` | one automatic repair round — the default |
| `2` | at most two automatic repair rounds |

Change it repo-globally for both platforms:

```bash
python3 .tools/agent-harness/harness.py configure --repair-rounds 1
```

Cursor's own stop-hook `loop_limit` is set to `null` deliberately. This does **not** create
an unbounded loop: the shared `max_rounds` value is the sole cross-platform limit. Codex
uses the same value with small generated state under `.agent-state/harness/`.

## Quality gate

Run it manually:

```bash
python3 .tools/agent-harness/harness.py check
```

Machine-readable result:

```bash
python3 .tools/agent-harness/harness.py check --json
```

The shipped orchestrator skeleton uses frozen, non-syncing `uv` invocations from the
namespaced orchestrator environment:

```bash
uv run --project .tools/work-package-orchestrator --frozen --no-sync ruff format --check --config .tools/work-package-orchestrator/pyproject.toml .tools/agent-harness .tools/work-package-orchestrator install_agent_tooling.py import_chatgpt_bundle.py import_agent_bundle.py
uv run --project .tools/work-package-orchestrator --frozen --no-sync ruff check --config .tools/work-package-orchestrator/pyproject.toml .tools/agent-harness .tools/work-package-orchestrator install_agent_tooling.py import_chatgpt_bundle.py import_agent_bundle.py
uv run --project .tools/work-package-orchestrator --frozen --no-sync mypy --config-file .tools/work-package-orchestrator/pyproject.toml .tools/agent-harness/harness.py install_agent_tooling.py import_agent_bundle.py import_chatgpt_bundle.py .tools/work-package-orchestrator/apply_to_repo.py .tools/work-package-orchestrator/apply_project_bundle.py .tools/work-package-orchestrator/run_work_packages.py
uv run --project .tools/work-package-orchestrator --frozen --no-sync pytest -q -c .tools/work-package-orchestrator/pyproject.toml .tools/work-package-orchestrator/tests
```

Ruff and mypy pass explicit config paths so root-level importer scripts and `.tools/**`
share one rule set even when the repository has no root `pyproject.toml`.

After `--configure-python`, the application profile replaces those commands with root
`pyproject.toml` linting:

```bash
uv run --frozen --no-sync ruff format --check .
uv run --frozen --no-sync ruff check .
uv run --frozen --no-sync mypy <target>
uv run --frozen --no-sync pytest -q
```

The commands themselves consume no model tokens. Tokens are used only if a failed command
causes an allowed repair round. Full command output is written under:

```text
.agent-state/harness/logs/
```

The hook sends only a bounded, relevant head/tail excerpt back to the agent.

## Git policy

### Interactive Cursor

Read-only Git runs immediately. A classified mutation returns Cursor's native `ask`
decision, so the user must approve it. `AGENTS.md` additionally prohibits the agent from
initiating a mutation unless the current user request explicitly asked for it.

### Interactive Codex

Read-only Git runs normally. A `UserPromptSubmit` hook records only Git operations that the
**current user prompt** explicitly authorizes. The shared `PreToolUse` hook denies every
classified mutation not covered by that current-turn authorization. Obvious German and
English imperatives such as “Committe …” or “Pushe …” are recognized conservatively.
For a guaranteed machine-readable authorization, use:

```text
[git:commit]
[git:commit,push]
[git:branch]
```

This marker must come from the user's prompt; the agent cannot self-authorize. Direct
mutation prefixes that require execution outside the sandbox are additionally configured
as native `prompt` rules in:

```text
.codex/rules/git.rules
```

Thus Codex has two layers: current-turn user intent and, where applicable, native execution
approval. Autonomous mode ignores all interactive authorization and always denies Git
mutations.

### Autonomous work-package loop

The orchestrator sets:

```text
AGENT_HARNESS_MODE=autonomous
```

In that mode both platform adapters deny classified Git mutations. Work packages cannot
override this policy. Commits, branch changes, merges, pulls, pushes, restore/reset/clean,
and similar operations remain separate user-controlled actions after the loop.

## Codex hook trust

Codex loads project hooks only after the `.codex/` layer and the current hook definitions
are trusted. Review them before first use in the Codex CLI:

```text
/hooks
```

Changing the hook definition changes its trust hash, so Codex asks for review again. This
is intentional.

## Manual diagnostics

Classify a shell command without running it:

```bash
python3 .tools/agent-harness/harness.py inspect-git \
  'cd src && git restore example.py'
```

Show effective configuration:

```bash
python3 .tools/agent-harness/harness.py show-config
```

Official platform references:

- Codex hooks: https://developers.openai.com/codex/hooks
- Codex rules: https://developers.openai.com/codex/rules
- Codex non-interactive mode: https://developers.openai.com/codex/noninteractive
- Cursor hooks: https://cursor.com/docs/hooks
