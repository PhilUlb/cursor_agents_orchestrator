# Install the Agent Harness and Work-Package Loop in an Existing Repository

This guide is the canonical setup path for the modular shared harness. It supports:

- **Linux**;
- **macOS**;
- **Windows through WSL**.

Native Windows and PowerShell are out of scope.

The target repository must select **exactly one** platform: Cursor or Codex. Switching the
platform inside an already provisioned repository is intentionally not an installer
operation; treat that as a reviewed migration.

## Components

The installer exposes two independently selectable components:

| Component | Installs |
|---|---|
| `harness` | deterministic quality gate, Git policy, bounded repair, selected platform hooks |
| `orchestrator` | work-package manifest/state/report loop and selected CLI provider |

They may be installed separately or together. Maximum behavior is shared when both are
installed: the orchestrator independently reruns the same harness gate after each package.

## 1. Put the distribution repository beside the target

Example:

```text
~/github_repos/
├── cursor_agents_orchestrator/
└── target_project/
```

Run all commands below from the distribution repository root.

## Fresh repository bootstrap

Distribution and target are separate sibling directories. The target must not live
inside the distribution, and the distribution must not live inside the target.

Example:

```text
~/github_repos/
├── cursor_agents_orchestrator/
└── new_project/
```

Initialize the target with `git init` for both documented providers. For Codex this is
mandatory. For Cursor it keeps the same reproducible repository workflow. Do not run the
installer against its own source repository. Do not migrate an existing Cursor repository
in-place to Codex.

For a truly empty target, use `--profile generic`.

### Cursor

```bash
mkdir -p ../new_project
git -C ../new_project init

python3 install_agent_tooling.py ../new_project \
  --platform cursor \
  --components harness,orchestrator \
  --profile generic \
  --dry-run

python3 install_agent_tooling.py ../new_project \
  --platform cursor \
  --components harness,orchestrator \
  --profile generic \
  --on-conflict merge
```

### Codex

```bash
mkdir -p ../new_project
git -C ../new_project init

python3 install_agent_tooling.py ../new_project \
  --platform codex \
  --components harness,orchestrator \
  --profile generic \
  --dry-run

python3 install_agent_tooling.py ../new_project \
  --platform codex \
  --components harness,orchestrator \
  --profile generic \
  --on-conflict merge
```

Then, from the target repository:

```bash
uv sync \
  --project .tools/work-package-orchestrator \
  --python 3.12 \
  --dev \
  --locked
```

Initial planning layer:

1. Copy the entire contents of the provider-neutral initial prompt into ChatGPT Pro:
   `.tools/work-package-orchestrator/prompts/chatgpt-pro-create-agent-work-packages.md`
2. Attach a ZIP of the complete current repository and a file named exactly
   `project_context.zip`.
3. Place `project_orchestrator_bundle.zip` in the repository root.
4. Import:

   ```bash
   python3 import_agent_bundle.py
   ```

5. Validate the contract:

   ```bash
   uv run --project .tools/work-package-orchestrator \
     python .tools/work-package-orchestrator/run_work_packages.py \
     --validate-only
   ```

6. Once real application tooling exists, configure deterministic harness commands and
   enable the gate.

The GitHub-template materialization path remains available as a Cursor-compatible
backward-compatibility / legacy template flow. A repository created from that Cursor
template is not switched in-place to Codex by the installer. The provider-neutral
from-scratch path is this modular installer from a separate distribution checkout.

## 2. Always start with a dry run

### Harness only, Codex, Python profile

```bash
python3 install_agent_tooling.py ../target_project \
  --platform codex \
  --components harness \
  --profile python \
  --dry-run
```

### Harness only, Cursor, Python profile

```bash
python3 install_agent_tooling.py ../target_project \
  --platform cursor \
  --components harness \
  --profile python \
  --dry-run
```

### Harness and autonomous work-package loop

```bash
python3 install_agent_tooling.py ../target_project \
  --platform codex \
  --components harness,orchestrator \
  --profile python \
  --dry-run
```

### Work-package loop only

```bash
python3 install_agent_tooling.py ../target_project \
  --platform cursor \
  --components orchestrator \
  --profile generic \
  --dry-run
```

An orchestrator-only installation can invoke Cursor or Codex but has no shared stop hook or
global quality commands unless the harness already exists. Installing both is the
recommended autonomous configuration.

## 3. Choose conflict semantics deliberately

The installer manages exact namespaced roots, never the whole `.tools` directory.

### Merge

```text
--on-conflict merge
```

Under merge:

- files inside already present versioned component roots remain unchanged;
- missing files may be added;
- existing active harness and orchestrator configs are preserved;
- explicitly managed special surfaces are still updated structurally:
  - the marked block in `AGENTS.md`;
  - the marked block in `.gitignore`;
  - managed handlers in `.cursor/hooks.json` or `.codex/hooks.json`;
- foreign hooks and content outside those managed blocks remain intact.

Use merge for a first non-destructive overlay.

### Overwrite

```text
--on-conflict overwrite
```

Overwrite updates versioned tooling only:

- `.tools/agent-harness`
- `.tools/work-package-orchestrator`
- importers (`import_agent_bundle.py`, `import_chatgpt_bundle.py`)
- the canonical guide under `docs/guides/`

Overwrite does **not** delete or replace:

- `.agent-state`
- `docs/source`
- `docs/architecture`
- `docs/work-packages`

Those planning and state surfaces are seed roots: even when the global policy is
overwrite, the installer only merges missing descendants there.

Overwrite is not a provider-migration mechanism. A detected provider conflict is
rejected under overwrite as well. Use overwrite when upgrading an earlier version of
this tooling, because merge intentionally preserves old runner and config files.
Review a dry run first.

The complete write phase is transactional across managed component roots, `AGENTS.md`,
`.gitignore`, and the selected platform root. A later failure restores the pre-installation
state. The opt-in Python phase additionally snapshots `pyproject.toml` and `uv.lock`.

The installer structurally merges existing `.cursor/hooks.json` or `.codex/hooks.json`
instead of replacing unrelated hooks. The Codex Git policy lives in the namespaced file:

```text
.codex/rules/git.rules
```

## 4. Install

After reviewing the dry run:

```bash
python3 install_agent_tooling.py ../target_project \
  --platform codex \
  --components harness,orchestrator \
  --profile python \
  --on-conflict overwrite
```

For a non-interactive execution after an independently reviewed dry run, add `--yes`.

## 5. Python tooling: conservative by default

`--profile python` is a uv-based convenience path. Without `--configure-python` it
requires an existing root `pyproject.toml` and an existing root `uv.lock`. It writes
gate commands but does **not** rewrite Poetry, PDM, Hatch, or other non-uv project
layouts. Those projects need a manually matching harness configuration.

Review the generated file:

```text
.tools/agent-harness/config/harness.json
```

The generated commands use:

```bash
uv run --frozen --no-sync ...
```

Therefore the application must already be synchronized with its uv environment before
the first hook-enforced stop.

`--configure-python` requires at least an existing root `pyproject.toml`. It may add the
three development tools through uv and append only completely missing Ruff/mypy sections.
For a truly empty repository, install with `--profile generic` first; do not start from
`--profile python` without a project root.

```bash
python3 install_agent_tooling.py ../target_project \
  --platform codex \
  --components harness,orchestrator \
  --profile python \
  --configure-python \
  --on-conflict overwrite
```

That opt-in may change `pyproject.toml` and `uv.lock`. The Python mutation phase backs up
and restores both files if `uv add` or TOML validation fails. Existing `[tool.ruff]` and
`[tool.mypy]` sections are never overwritten.

For a non-Python or empty repository, select `--profile generic`. The gate is installed
disabled with an empty command list. Add the project's real deterministic commands and
then enable it:

```bash
python3 .tools/agent-harness/harness.py configure --enable
```

### Orchestrator environment versus application lockfile

The namespaced orchestrator environment is synchronized independently from:

```text
.tools/work-package-orchestrator/uv.lock
```

Do not confuse that namespaced lockfile with the application project's root `uv.lock`.

## 6. Set the automatic repair ceiling

The default is **one automatic repair round**. Set another repository-global value during
installation:

```text
--repair-rounds 0
--repair-rounds 1
--repair-rounds 2
```

Or change it later from the target root:

```bash
python3 .tools/agent-harness/harness.py configure --repair-rounds 1
```

This one value governs both Cursor and Codex. It counts follow-ups after the initial failed
gate. Thus `1` means: initial implementation, gate failure, one repair attempt, final gate.

## 7. Verify the harness

From the target root:

```bash
python3 .tools/agent-harness/harness.py show-config
python3 .tools/agent-harness/harness.py check
```

Check Git classification without executing Git:

```bash
python3 .tools/agent-harness/harness.py inspect-git 'git status --short'
python3 .tools/agent-harness/harness.py inspect-git 'git reset --hard'
```

Expected classifications are `read_only` and `mutating`.

## 8. Platform-specific first use

### Codex

Verify authentication and CLI availability:

```bash
codex --version
```

Open Codex in the target repository and review/trust project hooks with:

```text
/hooks
```

The installed project config uses `workspace-write` and `on-request` for interactive use.
The Codex hook also requires the current user prompt to authorize each mutating Git
subcommand. Natural imperative requests are recognized conservatively; the deterministic
fallback is a prompt marker such as `[git:commit,push]`.

The autonomous runner uses a fresh ephemeral process per package:

```text
codex exec --ephemeral --sandbox workspace-write -
```

### Cursor

Verify CLI availability and authentication:

```bash
agent --version
agent status
```

The autonomous runner retains a fresh headless `agent --print` process per package.

## 9. Validate and run the work-package loop

If the `orchestrator` component was installed, create its environment from the shipped
lockfile before the first `uv run`:

```bash
uv sync \
  --project .tools/work-package-orchestrator \
  --python 3.12 \
  --dev \
  --locked
```

`--locked` installs the exact versions in `.tools/work-package-orchestrator/uv.lock` and
exits if that file does not match `pyproject.toml`. A harness-only installation does not
copy this lockfile and does not need this step. Check lockfile consistency without writing:

```bash
uv lock --check --project .tools/work-package-orchestrator
```

Validate contracts without invoking an agent:

```bash
uv run --project .tools/work-package-orchestrator \
  python .tools/work-package-orchestrator/run_work_packages.py \
  --validate-only
```

Display generated prompts only:

```bash
uv run --project .tools/work-package-orchestrator \
  python .tools/work-package-orchestrator/run_work_packages.py
```

Execute enabled packages:

```bash
uv run --project .tools/work-package-orchestrator \
  python .tools/work-package-orchestrator/run_work_packages.py \
  --execute
```

The runner sets `AGENT_HARNESS_MODE=autonomous`, which hard-denies Git mutations. After the
agent exits, the runner validates the completion report, reruns each WP-specific command,
then reruns the global harness gate. A package is complete only when all three layers pass.

## 10. Generate and import the project planning layer

The provider-neutral planning prompt is:

```text
.tools/work-package-orchestrator/prompts/chatgpt-pro-create-agent-work-packages.md
```

Copy the entire file into ChatGPT Pro and attach:

1. a ZIP of the complete current repository; and
2. the project-specific context archive named exactly `project_context.zip`.

It produces `project_orchestrator_bundle.zip` with the neutral manifest type:

```json
{
  "format_version": 1,
  "bundle_type": "work-package-project-layer"
}
```

Import the bundle from the target repository root with:

```bash
python3 import_agent_bundle.py
```

This entry point reuses the existing transactional importer and accepts both the neutral
type and the legacy `cursor-work-package-project-layer` value. The old
`import_chatgpt_bundle.py` remains unchanged for existing automation.

## 11. Migration from the Cursor-only configuration

The new runner still reads the legacy fields:

```json
{
  "cursor_command": ["agent", "--print", "--force", "--trust", "--model", "auto"],
  "prompt_via_stdin": false
}
```

It emits a migration warning but remains functional. New installations write the neutral
v2 shape:

```json
{
  "agent": {
    "provider": "cursor",
    "command": ["agent", "--print", "--force", "--trust", "--model", "auto"],
    "prompt_via_stdin": false
  }
}
```

The old `.tools/work-package-orchestrator/apply_to_repo.py` remains present for existing
automation. New repository setup should use `install_agent_tooling.py` because it supports
component selection, platform selection, exact `.tools` subtrees, managed AGENTS content,
and shared harness configuration.
