# Work Package Orchestrator — Cursor or Codex

This skeleton breaks a large implementation into sequentially executable work packages and
starts a **fresh Cursor CLI or Codex CLI process** for each work package. The repository
selects **exactly one** provider; switching later is a reviewed migration, not an installer
toggle. The tooling is intentionally isolated in its own namespace and works unchanged in
two modes of operation:

1. as a GitHub template for a new repository (Cursor-compatible legacy path);
2. as a conservative overlay for an already existing repository.

For a provider-neutral fresh bootstrap that can materialize either Cursor or Codex, use the
modular installer from a separate distribution checkout; see
`docs/guides/agent-harness-existing-repository.md` under **Fresh repository bootstrap**.

The orchestrator environment lives entirely under
`.tools/work-package-orchestrator/`. It replaces neither the application's `pyproject.toml`
nor its dependencies, tests, source directories, or build conventions.

## Target structure

```text
repository-root/
├── .tools/
│   └── work-package-orchestrator/
│       ├── apply_to_repo.py
│       ├── apply_project_bundle.py
│       ├── run_work_packages.py
│       ├── pyproject.toml
│       ├── .python-version
│       ├── config/
│       │   ├── orchestrator.json
│       │   └── work-package-prompt.md
│       ├── prompts/
│       │   ├── chatgpt-pro-create-agent-work-packages.md
│       │   ├── chatgpt-pro-create-follow-up-work-packages.md
│       │   └── legacy_chatgpt-pro-create-work-packages.md
│       └── tests/
├── .agent-state/
│   ├── status.example.json
│   └── reports/
│       └── .gitkeep
├── docs/
│   ├── source/
│   │   └── README.md
│   ├── architecture/
│   │   ├── decisions.md
│   │   ├── domain-model.md
│   │   └── target-architecture.md
│   └── work-packages/
│       ├── README.md
│       ├── _work-package-template.md
│       ├── manifest.yaml
│       └── WP-001-example.md
├── import_agent_bundle.py
├── import_chatgpt_bundle.py
├── AGENTS.md
├── README.md
├── LICENSE
└── .gitignore
```

In an existing repository, any other files and directories may sit alongside these paths.
The installer manages only the explicitly documented paths.

Prompt files:

| File | Purpose |
|---|---|
| `chatgpt-pro-create-agent-work-packages.md` | preferred provider-neutral initial planning prompt (prompt text only) |
| `chatgpt-pro-create-follow-up-work-packages.md` | provider-neutral append-only continuation prompt (prompt text only) |
| `legacy_chatgpt-pro-create-work-packages.md` | retained legacy Cursor-oriented initial prompt (prompt text only) |

Prompt files contain only the ChatGPT Pro prompt text. Operator instructions for
attachments, import, and follow-up overlay are in sections
[12](#12-generating-and-reimporting-project-architecture-and-work-packages-with-chatgpt-pro)
and
[18](#18-generating-and-applying-follow-up-work-packages).

Do not delete the preferred initial prompt or the legacy-prefixed retained prompt.

The planning layer has exactly one canonical location: `docs/`. There are no orchestrator
aliases at repository root named `source/`, `architecture/`, or `work-packages/`. The source
map is `docs/source/README.md`, stable architecture is under `docs/architecture/`, and every
manifest or work package is under `docs/work-packages/`. Importers, prompts, manifests, and
agents must use those paths exclusively.

<a id="toc"></a>
## Table of contents

1. [Where does the orchestrator live?](#1-where-does-the-orchestrator-live)
2. [Using as a GitHub template](#2-using-as-a-github-template)
3. [Applying to an existing repository](#3-applying-to-an-existing-repository)
4. [Which project files are deliberately not taken over?](#4-which-project-files-are-deliberately-not-taken-over)
5. [Installing `uv`](#5-installing-uv)
6. [Python and the isolated orchestrator environment](#6-python-and-the-isolated-orchestrator-environment)
7. [Installing the agent CLI (Cursor or Codex)](#7-installing-the-agent-cli-cursor-or-codex)
8. [Authenticating the agent CLI](#8-authenticating-the-agent-cli)
9. [Configuring the selected provider](#9-configuring-the-selected-provider)
10. [Verification shell and Windows](#10-verification-shell-and-windows)
11. [Preparing the repository before project specification](#11-preparing-the-repository-before-project-specification)
12. [Generating and reimporting project architecture and work packages with ChatGPT Pro](#12-generating-and-reimporting-project-architecture-and-work-packages-with-chatgpt-pro)
13. [Testing the agent CLI before the orchestrator](#13-testing-the-agent-cli-before-the-orchestrator)
14. [Validating orchestrator tooling](#14-validating-orchestrator-tooling)
15. [Run a prompt dry run first](#15-run-a-prompt-dry-run-first)
16. [Execute WP-001 in isolation](#16-execute-wp-001-in-isolation)
17. [Then start the remaining sequence](#17-then-start-the-remaining-sequence)
18. [Generating and applying follow-up work packages](#18-generating-and-applying-follow-up-work-packages)
19. [How context refresh works](#19-how-context-refresh-works)
20. [Failure and status behavior](#20-failure-and-status-behavior)
21. [Safety boundaries](#21-safety-boundaries)
22. [Compact start checklist](#22-compact-start-checklist)
23. [Sources and currency](#23-sources-and-currency)

<a id="1-where-does-the-orchestrator-live"></a>
# 1. Where does the orchestrator live?

[↑ Back to top](#toc)

The executable orchestrator itself lives here:

```text
.tools/work-package-orchestrator/run_work_packages.py
```

Its control files are:

```text
.tools/work-package-orchestrator/config/orchestrator.json
.tools/work-package-orchestrator/config/work-package-prompt.md
docs/work-packages/manifest.yaml
```

| File | Purpose |
|---|---|
| `.tools/work-package-orchestrator/run_work_packages.py` | Loads the manifest and status, starts a fresh Cursor or Codex process per WP, validates the completion report, re-runs the verifications independently, and updates the status. |
| `.tools/work-package-orchestrator/config/orchestrator.json` | Selected agent provider and command, shell, timeouts, report requirement, independent verification, and stop-on-failure. |
| `.tools/work-package-orchestrator/config/orchestrator.codex.example.json` | Example Codex `agent` block for repositories that select Codex instead of the shipped Cursor default. |
| `.tools/work-package-orchestrator/config/work-package-prompt.md` | Prompt template filled per run with WP ID, WP file, and verification commands. |
| `import_agent_bundle.py` | Preferred root entry point for structurally validated, transactional reimport of provider-neutral or legacy Cursor planning bundles; deletes a root handoff only after a successful `--validate-only`. |
| `import_chatgpt_bundle.py` | Legacy Cursor-compatible root importer retained for existing automation; prefer `import_agent_bundle.py` for new initial imports. |
| `.tools/work-package-orchestrator/apply_project_bundle.py` | Dependency-free low-level engine for ZIP allowlist, path safety, dry run, backups, and rollback. |
| `docs/work-packages/manifest.yaml` | Order, dependencies, activation status, and verification commands. |
| `.agent-state/status.json` | Created on the first real run and holds `running`, `failed`, or `completed` per WP. |
| `.agent-state/reports/WP-NNN.json` | Must be written by the respective agent as a completion report. |

All commands are invoked from the **repository root**. The namespaced default invocation
is:

```bash
uv run --project .tools/work-package-orchestrator \
  python .tools/work-package-orchestrator/run_work_packages.py
```


<a id="2-using-as-a-github-template"></a>
# 2. Using as a GitHub template

[↑ Back to top](#toc)

This GitHub-template path is retained as a Cursor-compatible backward-compatibility /
legacy materialization path. A repository created from this Cursor-oriented template
is not migrated in-place to Codex by the installer. For a provider-neutral fresh
repository, use the modular installer from a separate distribution checkout; see
`docs/guides/agent-harness-existing-repository.md` under **Fresh repository bootstrap**.

1. Create a new GitHub repository.
2. Copy the full contents of this skeleton into the repository root.
3. Commit and push the contents.
4. Enable the template feature under **Settings → General → Template repository**.
5. Create new projects via **Use this template**.

A repository created from the template already has exactly the same target structure as an
existing repository set up via overlay. The apply script does not need to be run again
there.

Before the first agent run, `AGENTS.md`, `docs/source/README.md`, the architecture
templates, the example WP, and the manifest must be replaced with project-specific
versions. The preferred provider-neutral ChatGPT Pro prompt produces this coherent
planning layer under:

```text
.tools/work-package-orchestrator/prompts/chatgpt-pro-create-agent-work-packages.md
```

The retained legacy Cursor-oriented initial prompt remains at:

```text
.tools/work-package-orchestrator/prompts/legacy_chatgpt-pro-create-work-packages.md
```


<a id="3-applying-to-an-existing-repository"></a>
# 3. Applying to an existing repository

[↑ Back to top](#toc)

Unpack or clone this skeleton outside the target repository. Then, from the skeleton
root, run:

```bash
python3 .tools/work-package-orchestrator/apply_to_repo.py /path/to/target-repo
```

On Windows PowerShell:

```powershell
py .tools\work-package-orchestrator\apply_to_repo.py C:\Path\to\TargetRepo
```

The apply script uses only the Python standard library and requires Python 3.10 or newer.
`uv` and the selected agent CLI (Cursor or Codex) do not need to be installed yet for this
copy step. This overlay path remains Cursor-oriented by default; for an explicit Codex
materialization use `install_agent_tooling.py --platform codex` as documented in
`docs/guides/agent-harness-existing-repository.md`.

## Managed paths

The installer treats each of the following entries as its own conflict surface rooted at
the repository root:

```text
.tools
.agent-state
AGENTS.md
import_agent_bundle.py
import_chatgpt_bundle.py
docs/source/README.md
docs/architecture
docs/work-packages
README.md
LICENSE
.gitignore
```

Important: `docs/source/README.md`, `docs/architecture`, and `docs/work-packages` are three
separate conflict surfaces. The entire `docs` directory is never managed as a single unit.
For `docs/source`, the installer explicitly manages only the README; existing
specifications or other files alongside it remain untouched even on overwrite. An overwrite
of `docs/architecture` replaces only that subtree and leaves the source files,
`docs/work-packages`, and all other documentation areas unchanged. If `docs/` is missing
entirely, the installer may create the necessary parent directories; it never replaces,
merges, or deletes `docs/` itself.

`README.md`, `LICENSE`, and `.gitignore` are also handled conservatively. If you choose
**Merge** for a file that already exists, the existing file remains completely untouched.
The full guide is always available additionally under
`.tools/work-package-orchestrator/README.md`.

## Conflict gate: Overwrite, Merge, or Abort

For each managed path that already exists, the script asks separately:

```text
[O] Overwrite
[M] Merge
[A] Abort
```

The semantics are intentionally strict:

- **Overwrite** fully deletes the existing file or directory tree at exactly that path and
  replaces it with the skeleton version. For `.tools`, that means the entire existing
  `.tools` directory would be replaced, not merely a subdirectory.
- **Merge** is not a content-level text merge. Only missing files, directories, and
  symlinks are added. Existing files and symlinks remain byte-identical; existing
  directories are preserved and may receive missing child entries. If, for example, an
  existing file blocks a skeleton subdirectory of the same name, the entire affected
  subtree is skipped.
- **Abort** cancels the entire operation. All conflict decisions are collected during
  preflight; at that point no target file has been modified yet.

Before every merge, the script automatically produces an exact dry run. Among other
things, the console shows:

```text
ADD DIR   .tools/work-package-orchestrator/config
ADD FILE  .tools/work-package-orchestrator/run_work_packages.py
KEEP      AGENTS.md — target file already exists
```

Only then is there a final confirmation for the entire plan. On an unexpected I/O error,
the installer attempts to roll back changes already applied.

## Installer options

Plan only, change nothing:

```bash
python3 .tools/work-package-orchestrator/apply_to_repo.py \
  /path/to/target-repo \
  --dry-run
```

Merge all conflicts without individual prompts, show the plan, and confirm at the end:

```bash
python3 .tools/work-package-orchestrator/apply_to_repo.py \
  /path/to/target-repo \
  --on-conflict merge
```

Non-interactive merge after the plan has been shown:

```bash
python3 .tools/work-package-orchestrator/apply_to_repo.py \
  /path/to/target-repo \
  --on-conflict merge \
  --yes
```

Non-interactive overwrite is destructive and should only be used after a separate dry
run:

```bash
python3 .tools/work-package-orchestrator/apply_to_repo.py \
  /path/to/target-repo \
  --on-conflict overwrite \
  --yes
```

By default the script expects a `.git` file or `.git` directory in the target. For a
directory that has not yet been initialized, the check can be deliberately disabled:

```bash
python3 .tools/work-package-orchestrator/apply_to_repo.py \
  /path/to/target \
  --allow-non-git
```

Generated caches, `.venv`, `.DS_Store`, `__MACOSX`, and Python bytecode are never
propagated from the skeleton into a target repository by the installer. The namespaced
lockfile `.tools/work-package-orchestrator/uv.lock` is part of the orchestrator payload
and is copied with that component. A target application's own root `uv.lock` is not in
the payload and is never overwritten.


<a id="4-which-project-files-are-deliberately-not-taken-over"></a>
# 4. Which project files are deliberately not taken over?

[↑ Back to top](#toc)

The skeleton contains **no** repository-root:

```text
pyproject.toml
uv.lock
src/
tests/
config/
scripts/
```

That way the orchestrator installation overwrites neither the application runtime nor its
dependencies or project structure. `docs/source/` and `docs/architecture/` are the only
additional project-specific planning layer; they initially contain deliberately generic
Markdown templates and are worked out project-specifically together with the work packages
before implementation. The only `pyproject.toml` lives in isolation under:

```text
.tools/work-package-orchestrator/pyproject.toml
```

Verification commands from the work packages are still invoked from the repository root.
An application project present there can therefore continue to use its own commands, such
as `uv run pytest`, `npm test`, `pnpm lint`, `cargo test`, or `dotnet test`.


<a id="5-installing-uv"></a>
# 5. Installing `uv`

[↑ Back to top](#toc)

`uv` is not part of Python and must be installed once.

## macOS, Linux, or Windows under WSL

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Then open a new terminal or, for example:

```bash
exec "$SHELL" -l
```

Verify:

```bash
uv --version
```

## Windows PowerShell

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

Alternatively via WinGet:

```powershell
winget install --id=astral-sh.uv -e
```

Official documentation:

- https://docs.astral.sh/uv/getting-started/installation/


<a id="6-python-and-the-isolated-orchestrator-environment"></a>
# 6. Python and the isolated orchestrator environment

[↑ Back to top](#toc)

Python does not necessarily need to be installed separately beforehand. `uv` can manage
the required version itself. The tooling targets Python 3.12:

```bash
uv python install 3.12
```

Verify:

```bash
uv python find 3.12
```

Then from the repository root:

```bash
uv sync \
  --project .tools/work-package-orchestrator \
  --python 3.12 \
  --dev \
  --locked
```

This creates exclusively under the tool namespace:

```text
.tools/work-package-orchestrator/.venv/
```

The namespaced lockfile is already part of the tooling:

```text
.tools/work-package-orchestrator/uv.lock
```

`--locked` installs that exact resolution and exits if `pyproject.toml` and the lockfile
disagree. It does not rewrite the lockfile. Check consistency without installing:

```bash
uv lock --check --project .tools/work-package-orchestrator
```

A virtual environment does not need to be created or activated manually. As long as
commands are run via `uv run --project .tools/work-package-orchestrator --frozen --no-sync ...`,
`uv` uses the namespaced environment without changing the lockfile or the `.venv`.

Official documentation:

- https://docs.astral.sh/uv/guides/install-python/
- https://docs.astral.sh/uv/guides/projects/


<a id="7-installing-the-agent-cli-cursor-or-codex"></a>
# 7. Installing the agent CLI (Cursor or Codex)

[↑ Back to top](#toc)

Install **only** the CLI that matches the selected repository platform. Do not install both
with the expectation of switching per package; the orchestrator uses one configured
provider for the whole sequence.

## Cursor

### macOS, Linux, or Windows under WSL

```bash
curl https://cursor.com/install -fsS | bash
```

The official installer currently places both `agent` and `cursor-agent` under
`~/.local/bin`; `agent` is the primary command.

If `~/.local/bin` is not yet on your `PATH`:

#### Bash

```bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc
source ~/.bashrc
```

#### Zsh

```bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zshrc
source ~/.zshrc
```

### Windows native via PowerShell

```powershell
irm 'https://cursor.com/install?win32=true' | iex
```

Verify:

```bash
agent --version
agent --help
```

Manual update:

```bash
agent update
```

Official documentation:

- https://cursor.com/docs/cli/installation.md
- https://cursor.com/docs/cli/reference/parameters.md

## Codex

### macOS, Linux, or Windows under WSL

```bash
curl -fsSL https://chatgpt.com/codex/install.sh | sh
```

### Windows native via PowerShell

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://chatgpt.com/codex/install.ps1 | iex"
```

Alternative package-manager installs:

```bash
npm install -g @openai/codex
```

```bash
brew install --cask codex
```

Verify:

```bash
codex --version
codex --help
```

Official documentation:

- https://developers.openai.com/codex/cli
- https://github.com/openai/codex



<a id="8-authenticating-the-agent-cli"></a>
# 8. Authenticating the agent CLI

[↑ Back to top](#toc)

## Cursor

Recommended browser login:

```bash
agent login
agent status
```

List available models:

```bash
agent models
```

On a machine without a browser that opens automatically:

```bash
NO_OPEN_BROWSER=1 agent login
```

For automation, an API key may alternatively be set exclusively via the environment:

```bash
export CURSOR_API_KEY="..."
```

Never write API keys into `orchestrator.json`, `.env`, work packages, completion reports,
or Git.

Official documentation:

- https://cursor.com/docs/cli/reference/authentication.md

## Codex

Recommended interactive sign-in (ChatGPT plan or another available method):

```bash
codex login
codex login status
```

For API-key authentication in automation, follow the official Codex auth docs and keep
credentials out of the repository. Prefer environment- or host-managed secrets; never
write API keys into `orchestrator.json`, `.env`, work packages, completion reports, or
Git.

When harness hooks are installed for Codex, open the interactive CLI in the repository
and review/trust project hooks with:

```text
/hooks
```

Official documentation:

- https://developers.openai.com/codex/auth
- https://developers.openai.com/codex/cli/reference



<a id="9-configuring-the-selected-provider"></a>
# 9. Configuring the selected provider

[↑ Back to top](#toc)

The shipped default configuration selects **Cursor**:

```json
{
  "version": 2,
  "agent": {
    "provider": "cursor",
    "command": [
      "agent",
      "--print",
      "--force",
      "--trust",
      "--model",
      "auto"
    ],
    "prompt_via_stdin": false
  }
}
```

| Option | Effect |
|---|---|
| `--print` | Non-interactive headless run; the process exits after the task. |
| `--force` | In print mode, allows actual file changes and shell commands without individual confirmation. |
| `--trust` | Trusts the workspace in headless mode so no trust dialog blocks. |
| `--model auto` | Explicitly selects Cursor Auto. |

`--force` grants the agent far-reaching rights within the repository workspace. Use the
orchestrator only in a controlled repository with a backup or a clean Git starting point.

If `agent` collides with another program on your machine, change only the first entry in
`orchestrator.json` to:

```json
"cursor-agent"
```

After a standard installation, both commands point to the same Cursor CLI binary.

For **Codex**, use the shipped example (or materialize via
`install_agent_tooling.py --platform codex`):

```json
{
  "version": 2,
  "agent": {
    "provider": "codex",
    "command": [
      "codex",
      "exec",
      "--ephemeral",
      "--sandbox",
      "workspace-write",
      "-"
    ],
    "prompt_via_stdin": true
  }
}
```

| Option | Effect |
|---|---|
| `codex exec` | Non-interactive one-shot execution suitable for automation. |
| `--ephemeral` | Fresh process/session per work package; no continued conversation. |
| `--sandbox workspace-write` | Allows writes inside the workspace while keeping a defined sandbox. |
| `-` with `prompt_via_stdin: true` | Reads the rendered work-package prompt from stdin. |

The example file is:

```text
.tools/work-package-orchestrator/config/orchestrator.codex.example.json
```

Legacy `cursor_command` configs still run with a migration warning. New installs should
use the v2 `agent` object above. The repository must keep exactly one selected provider.



<a id="10-verification-shell-and-windows"></a>
# 10. Verification shell and Windows

[↑ Back to top](#toc)

The default configuration runs every manifest command with the following shell:

```json
"verification_shell": ["bash", "-lc"]
```

This is robust on macOS, Linux, and WSL. For Windows projects, WSL is the recommended path
when the work packages use Bash commands:

```text
Windows
└── WSL 2 / Ubuntu
    ├── Target repository
    ├── uv and Python
    ├── Cursor CLI or Codex CLI
    └── Orchestrator
```

Native Windows execution is possible if you formulate the verification commands
accordingly and configure a shell such as:

```json
"verification_shell": ["powershell", "-NoProfile", "-Command"]
```


<a id="11-preparing-the-repository-before-project-specification"></a>
# 11. Preparing the repository before project specification

[↑ Back to top](#toc)

## Check the Git starting point

```bash
git status --short
```

Before an agent run, existing manual changes should be known and secured. A Git identity
is not required for `git status` and `git diff`. The generic default in `AGENTS.md`
forbids automated commits.

## Clear old execution state

For a fully fresh run, no previous package may count as completed:

```bash
rm -f .agent-state/status.json
find .agent-state/reports \
  -type f \
  ! -name '.gitkeep' \
  -delete
```

Afterwards the following should be present:

```text
.agent-state/
├── .gitignore
├── status.example.json
└── reports/
    └── .gitkeep
```


<a id="12-generating-and-reimporting-project-architecture-and-work-packages-with-chatgpt-pro"></a>
# 12. Generating and reimporting project architecture and work packages with ChatGPT Pro

[↑ Back to top](#toc)

Create two ZIP files:

1. the complete current repository as a repo ZIP;
2. all additional specifications, architecture documents, findings, and decisions as a
   file with the exact name `project_context.zip`.

Copy the entire contents of the preferred provider-neutral prompt into ChatGPT Pro:

```text
.tools/work-package-orchestrator/prompts/chatgpt-pro-create-agent-work-packages.md
```

Attach the repository ZIP and `project_context.zip`.

The retained legacy Cursor-oriented initial prompt is at
`.tools/work-package-orchestrator/prompts/legacy_chatgpt-pro-create-work-packages.md`.
Use the same attachment pattern when running that legacy prompt. A later append-only
continuation uses a different overlay and prompt; see section 18.

The prompt restricts ChatGPT Pro to modifying only:

```text
AGENTS.md
docs/source/README.md
docs/architecture/*.md
docs/work-packages/**
.tools/work-package-orchestrator/config/orchestrator.json
.tools/work-package-orchestrator/config/work-package-prompt.md
```

ChatGPT Pro is instructed **not to implement any application code**. In the same run it
replaces the source map, architecture templates, and agent rules, produces the full WP
sequence, and returns exactly one file:

```text
project_orchestrator_bundle.zip
```

## Required ZIP structure

The ZIP is a repository-relative overlay and has **no enclosing top-level folder**. It
must contain at least:

```text
project_orchestrator_bundle.zip
├── _bundle_manifest.json
├── AGENTS.md
└── docs/
    ├── source/
    │   └── README.md
    ├── architecture/
    │   ├── decisions.md
    │   ├── domain-model.md
    │   └── target-architecture.md
    └── work-packages/
        ├── README.md
        ├── manifest.yaml
        └── WP-NNN-<project-specific-slug>.md
```

Additional direct `docs/architecture/*.md` files, WP support files, and the two
orchestrator configuration files are allowed. Application code, tests, CI, dependencies,
lockfiles, symlinks, binaries, wrapper directories, or any other repository paths are not
allowed.

`_bundle_manifest.json` has exactly this schema for the preferred provider-neutral
bundle:

```json
{
  "format_version": 1,
  "bundle_type": "work-package-project-layer",
  "add_or_replace": [
    "AGENTS.md",
    "docs/source/README.md",
    "docs/architecture/decisions.md",
    "docs/architecture/domain-model.md",
    "docs/architecture/target-architecture.md",
    "docs/work-packages/README.md",
    "docs/work-packages/manifest.yaml",
    "docs/work-packages/WP-001-project-foundation.md"
  ],
  "delete": [
    "docs/work-packages/WP-001-example.md"
  ]
}
```

`import_agent_bundle.py` also accepts the legacy Cursor type
`cursor-work-package-project-layer`. Prefer the neutral type for new planning runs.

Every payload file must appear exactly once in `add_or_replace`. `delete` may contain only
direct, retired `docs/work-packages/WP-*.md` files. That way the example WP or an older
WP sequence cannot remain unnoticed alongside the new sequence.

## One-command reimport from the repository root

Use either of these equivalent handoff forms:

```text
<repository-root>/project_orchestrator_bundle.zip
```

or an already unzipped directory whose manifest is directly inside it:

```text
<repository-root>/project_orchestrator_bundle/
├── _bundle_manifest.json
├── AGENTS.md
└── docs/
```

Do not add another wrapper directory below `project_orchestrator_bundle/`. When both the ZIP
and directory exist, the ZIP takes precedence. Known macOS packaging artifacts (`.DS_Store`
and anything below `__MACOSX/`) are ignored in either form.

Then run the preferred provider-neutral importer:

```bash
python3 import_agent_bundle.py
```

On Windows PowerShell:

```powershell
py import_agent_bundle.py
```

The root importer proceeds without further prompts in this order:

1. checks that the repository, low-level importer, and selected bundle input are present;
2. exposes a ZIP or unzipped directory through the same validation engine while filtering
   only the known OS artifacts named above;
3. validates archive/path security, manifest schema, allowlist, UTF-8, required files, WP
   filenames, remaining skeleton placeholders, and the complete cleanup of existing
   `WP-*.md` files;
4. shows the exact plan as `ADD`, `REPLACE`, `DELETE`, or `DELETE-MISSING`;
5. before the first file change, checks that the already initialized namespaced `.venv`
   exists and can load PyYAML;
6. creates transactional backups and applies only the manifested files;
7. within **the same transaction**, using the already initialized
   `.tools/work-package-orchestrator/.venv`, runs the full orchestrator gate:

   ```bash
   python .tools/work-package-orchestrator/run_work_packages.py --validate-only
   ```

8. on error, rolls back all bundle changes;
9. deletes a root-level input ZIP or directory only after a fully successful import and a
   passed `--validate-only`.

Deleting the root handoff copy after successful import is intentional. Inputs outside the
repository root are retained automatically.

## Dry run and retaining the input

Validate the ZIP or directory handoff structure and show the file plan:

```bash
python3 import_agent_bundle.py --dry-run
```

The dry run changes nothing and retains the input. The final WP/manifest contract is
additionally checked during the real import inside the rollback transaction via
`--validate-only`.

Import successfully but exceptionally keep the root-level ZIP or directory. The historical
option name remains valid for compatibility:

```bash
python3 import_agent_bundle.py --keep-zip
```

A different ZIP or directory path is explicitly supported; an input outside the repository
root is not deleted for safety reasons even without `--keep-zip`:

```bash
python3 import_agent_bundle.py \
  --bundle /path/to/project_orchestrator_bundle.zip
```

```bash
python3 import_agent_bundle.py \
  --bundle /path/to/project_orchestrator_bundle
```

## Error output for manual correction or a ChatGPT Pro second pass

On every validation or import error:

- the input ZIP or directory is **not** deleted;
- file changes already started successfully are rolled back;
- the console contains a deterministic error code and the concrete cause;
- additionally, the following is created in the repository root:

```text
project_orchestrator_bundle.validation-errors.txt
```

The report contains the problem, correction instructions, and repository status. For
errors in the bundle or WP contract it also includes a ready-made second-pass handoff.
For local setup, environment, invocation, or cleanup problems it instead states
explicitly that another ChatGPT Pro pass would not fix anything. You can either correct a
bundle or contract path manually, or give ChatGPT Pro the rejected bundle content plus
this report and the same original inputs. The required second-pass output remains a ZIP
named `project_orchestrator_bundle.zip`. The import script makes no LLM calls whatsoever.

The shipped template `.gitignore` includes the error report and both supported root handoff
forms, plus `/follow_up_work_packages_bundle.zip`. If the skeleton is applied to an
existing repository with **Merge**, that repository's existing `.gitignore` remains
untouched by definition; add `/project_orchestrator_bundle.zip`,
`/project_orchestrator_bundle/`, `/project_orchestrator_bundle.validation-errors.txt`,
and `/follow_up_work_packages_bundle.zip` there if needed. A dry run also does not
modify an existing older error report. After a successful real import it is removed.

`project_orchestrator_bundle.zip` is the complete initial planning-layer bundle.
`follow_up_work_packages_bundle.zip` is a small append-only manual overlay. Neither
`import_agent_bundle.py` nor `import_chatgpt_bundle.py` is a delta importer; do not
pass the follow-up ZIP to either importer.

## Low-level importer

For diagnostics and special cases the engine remains directly usable:

```bash
python3 .tools/work-package-orchestrator/apply_project_bundle.py \
  /path/to/project_orchestrator_bundle.zip \
  --dry-run
```

The normal workflow uses `python3 import_agent_bundle.py`. That compatibility wrapper
reuses the established transactional import path, accepts both
`work-package-project-layer` and legacy `cursor-work-package-project-layer`, and
combines the full bundle contract, the final orchestrator gate, and safe cleanup of the
selected root handoff into a closed flow.

## Legacy Cursor importer compatibility

`import_chatgpt_bundle.py` and the legacy bundle type
`cursor-work-package-project-layer` remain present for existing Cursor automation.
They must not be removed or functionally broken. New initial imports should use
`import_agent_bundle.py` and the neutral type `work-package-project-layer`. The
legacy Cursor-oriented planning prompt remains at:

```text
.tools/work-package-orchestrator/prompts/legacy_chatgpt-pro-create-work-packages.md
```

Direct legacy invocation remains available when an existing automation already depends
on that entry point:

```bash
python3 import_chatgpt_bundle.py
```


<a id="13-testing-the-agent-cli-before-the-orchestrator"></a>
# 13. Testing the agent CLI before the orchestrator

[↑ Back to top](#toc)

## Cursor

First a read-only smoke test without `--force`:

```bash
agent \
  --print \
  --mode=ask \
  --trust \
  --model auto \
  "Read AGENTS.md and state the repository Git policy in one sentence. Do not edit files."
```

This checks at the same time:

- installation;
- authentication;
- repository access;
- workspace trust;
- Auto model;
- non-interactive print mode.

Then again:

```bash
agent status
```

## Codex

First confirm the CLI and credentials:

```bash
codex --version
codex login status
```

Then a non-interactive smoke prompt that must not edit files, using the same ephemeral
`exec` shape the orchestrator uses:

```bash
printf '%s\n' \
  'Read AGENTS.md and state the repository Git policy in one sentence. Do not edit files.' \
  | codex exec --ephemeral --sandbox workspace-write -
```

This checks installation, authentication, repository access, and non-interactive `exec`
mode with an ephemeral process.



<a id="14-validating-orchestrator-tooling"></a>
# 14. Validating orchestrator tooling

[↑ Back to top](#toc)

The repository-global quality gate in `.tools/agent-harness/config/harness.json` uses the
namespaced orchestrator Ruff, mypy, and pytest configs for skeleton tooling. Run it from
the repository root:

```bash
python3 .tools/agent-harness/harness.py check
```

Manual Ruff checks should pass the same `--config` flag:

```bash
uv run --project .tools/work-package-orchestrator \
  ruff check \
  --config .tools/work-package-orchestrator/pyproject.toml \
  import_agent_bundle.py \
  import_chatgpt_bundle.py \
  .tools/work-package-orchestrator
```

```bash
uv run --project .tools/work-package-orchestrator \
  mypy \
  --config-file .tools/work-package-orchestrator/pyproject.toml \
  .tools/agent-harness/harness.py \
  install_agent_tooling.py \
  import_agent_bundle.py \
  import_chatgpt_bundle.py \
  .tools/work-package-orchestrator/apply_to_repo.py \
  .tools/work-package-orchestrator/apply_project_bundle.py \
  .tools/work-package-orchestrator/run_work_packages.py
```

```bash
uv run --project .tools/work-package-orchestrator \
  pytest -q \
  -c .tools/work-package-orchestrator/pyproject.toml \
  .tools/work-package-orchestrator/tests
```

Then check the manifest, Markdown metadata, dependencies, verification commands,
completion-report paths, and configuration:

```bash
uv run --project .tools/work-package-orchestrator \
  python .tools/work-package-orchestrator/run_work_packages.py \
  --validate-only
```

In the unmodified skeleton the example WP is disabled. Validation should output something
along these lines:

```text
Validated 1 work package(s); 0 enabled.
Agent provider: cursor
Agent command: ['agent', '--print', '--force', '--trust', '--model', 'auto']
Verification shell: ['bash', '-lc']
Global gate: enabled
Manifest and Markdown package contracts are consistent.
```

A Codex repository prints `Agent provider: codex` and the configured `codex exec ...`
command instead. After project specification, all real WPs must be enabled and the
displayed count must rise accordingly.


<a id="15-run-a-prompt-dry-run-first"></a>
# 15. Run a prompt dry run first

[↑ Back to top](#toc)

The following command does not yet start a Cursor or Codex agent; it only shows the fully
rendered prompt for a package:

```bash
uv run --project .tools/work-package-orchestrator \
  python .tools/work-package-orchestrator/run_work_packages.py \
  --only WP-001
```

Check in particular:

- correct WP file;
- correct authoritative inputs;
- exact verification commands;
- no-git-commit rule;
- completion-report path;
- no unsatisfied placeholders;
- sufficiently small and unambiguous scope.


<a id="16-execute-wp-001-in-isolation"></a>
# 16. Execute WP-001 in isolation

[↑ Back to top](#toc)

Do not start all packages immediately. First test the full mechanism with WP-001:

```bash
uv run --project .tools/work-package-orchestrator \
  python .tools/work-package-orchestrator/run_work_packages.py \
  --execute \
  --only WP-001
```

Then inspect:

```bash
cat .agent-state/status.json
cat .agent-state/reports/WP-001.json
```

The report must contain at least:

```text
work_package
status
summary
files_changed
interfaces_added_or_changed
verification
architecture_decisions
deviations
remaining_issues
```

The orchestrator accepts `completed` only when:

1. the configured Cursor or Codex process exited successfully;
2. the report is present, syntactically valid, and complete;
3. the report marks all manifest commands as `passed`;
4. the orchestrator subsequently runs the same commands successfully itself.


<a id="17-then-start-the-remaining-sequence"></a>
# 17. Then start the remaining sequence

[↑ Back to top](#toc)

Once WP-001 has completed cleanly:

```bash
uv run --project .tools/work-package-orchestrator \
  python .tools/work-package-orchestrator/run_work_packages.py \
  --execute \
  --from WP-002
```

Alternatively, invoke the full sequence again:

```bash
uv run --project .tools/work-package-orchestrator \
  python .tools/work-package-orchestrator/run_work_packages.py \
  --execute
```

Already completed packages are skipped based on `.agent-state/status.json`. A failed
package can be targeted for a retry after correction:

```bash
uv run --project .tools/work-package-orchestrator \
  python .tools/work-package-orchestrator/run_work_packages.py \
  --execute \
  --only WP-017
```

An already successfully completed package is only repeated with explicit approval:

```bash
uv run --project .tools/work-package-orchestrator \
  python .tools/work-package-orchestrator/run_work_packages.py \
  --execute \
  --only WP-017 \
  --rerun-completed
```


<a id="18-generating-and-applying-follow-up-work-packages"></a>
# 18. Generating and applying follow-up work packages

[↑ Back to top](#toc)

Use this workflow when an existing work-package sequence is already in the repository
and new requirements must be added without regenerating the original planning layer.

## When to use it

Use the follow-up workflow after the initial planning-layer bundle has been imported
and you need an append-only continuation: new packages that extend the currently
implemented repository. Do not use it to replace the original sequence, rewrite
historical packages, or rebuild `AGENTS.md`, the source map, or architecture documents
inside the planning ZIP.

## Why historical work packages are immutable

Existing WP Markdown files are immutable historical planning records. Existing manifest
entries keep their original IDs, titles, paths, dependency lists, enabled flags, and
verification commands. They must not be renamed, reordered, deleted, disabled,
rewritten, or renumbered.

Corrections to old work become new remediation or migration packages. The first new ID
is exactly one greater than the numerically highest existing ID.

## Complete initial bundle versus follow-up overlay

`project_orchestrator_bundle.zip` is the complete initial planning-layer bundle. It
includes `_bundle_manifest.json`, `AGENTS.md`, the source map, architecture, the full
WP sequence, and is imported by a complete-bundle importer.

`follow_up_work_packages_bundle.zip` is a small append-only manual overlay. It contains
only the complete updated `docs/work-packages/manifest.yaml` and the newly created WP
Markdown files. It has no `_bundle_manifest.json` and no enclosing wrapper directory.

Neither `import_agent_bundle.py` nor `import_chatgpt_bundle.py` is a delta importer.
Do not pass the follow-up ZIP to either importer. After manual application,
`run_work_packages.py --validate-only` is the deterministic contract gate. Manual
extraction is not transactional.

## Dedicated prompt

Copy the entire contents of the provider-neutral follow-up prompt into ChatGPT Pro:

```text
.tools/work-package-orchestrator/prompts/chatgpt-pro-create-follow-up-work-packages.md
```

There is exactly one shared follow-up prompt for Cursor and Codex.

## Required inputs

Provide ChatGPT Pro with:

1. a ZIP of the complete current repository;
2. follow-up requirements through any combination of ZIP archives, individual
   documents, additional files, or the surrounding ChatGPT conversation.

No specific filename is required for follow-up context.

## Expected ZIP structure

```text
follow_up_work_packages_bundle.zip
└── docs/
    └── work-packages/
        ├── manifest.yaml
        ├── WP-<next-ID>-<slug>.md
        └── WP-<final-new-ID>-<slug>.md
```

The archive must include every existing manifest entry unchanged and in original
order, plus the newly appended entries, and only the newly created WP files.

## Preserve execution state

Do not delete `.agent-state/status.json` or existing `.agent-state/reports/*.json`.
The follow-up overlay must not include `.agent-state/**`. Historical completion
status remains the record of already finished packages.

A fresh clone does not automatically retain Git-ignored execution state. Copy
`.agent-state/status.json` and the existing reports from the machine that ran the
original sequence, or the orchestrator will treat historical packages as not
completed.

## Review, overlay, validate, and execute

Use Linux, macOS, or WSL. From the repository root:

1. Review the ZIP before extraction:

```bash
unzip -l follow_up_work_packages_bundle.zip
```

Confirm that it contains only `docs/work-packages/manifest.yaml` and new
`docs/work-packages/WP-*.md` files, and that no historical WP file,
`_bundle_manifest.json`, `.agent-state`, `.tools`, application code, or other
disallowed path is present.

2. Apply it over the repository root. Keep a known Git starting point first;
   extraction overwrites `docs/work-packages/manifest.yaml` in place and is not
   transactional:

```bash
unzip follow_up_work_packages_bundle.zip
```

3. Review the Git diff, limited to `docs/work-packages`:

```bash
git status --short -- docs/work-packages
git diff -- docs/work-packages
```

4. Run the deterministic orchestrator contract gate:

```bash
uv run --project .tools/work-package-orchestrator \
  python .tools/work-package-orchestrator/run_work_packages.py \
  --validate-only
```

5. Dry-run the prompt for the first new work package, replacing `WP-0NN` with the
   actual first new ID:

```bash
uv run --project .tools/work-package-orchestrator \
  python .tools/work-package-orchestrator/run_work_packages.py \
  --only WP-0NN
```

6. Execute beginning at the first new ID. Do not start from WP-001 and do not use
   `--rerun-completed` in a normal continuation; that flag re-executes already
   completed historical packages:

```bash
uv run --project .tools/work-package-orchestrator \
  python .tools/work-package-orchestrator/run_work_packages.py \
  --execute \
  --from WP-0NN
```

7. Inspect the first new completion report, replacing the ID as needed:

```bash
cat .agent-state/status.json
cat .agent-state/reports/WP-0NN.json
```

The shipped template `.gitignore` ignores `/follow_up_work_packages_bundle.zip`. If
this skeleton was applied to an existing repository with non-destructive **Merge**,
the target `.gitignore` may have been left untouched; add that exact ignore entry
manually in that case.

## Operator checklist

```text
[ ] Current repository ZIP prepared
[ ] Follow-up requirements provided (any files or conversation; no required filename)
[ ] Follow-up ChatGPT Pro prompt executed
[ ] follow_up_work_packages_bundle.zip reviewed with unzip -l
[ ] Overlay extracted over the repository root
[ ] Git diff limited to docs/work-packages reviewed
[ ] Historical WP files unchanged
[ ] .agent-state/status.json and existing reports preserved
[ ] Fresh-clone execution state copied if this is not the original working tree
[ ] --validate-only succeeded
[ ] Prompt dry run for the first new WP reviewed
[ ] Sequence started with --from <first-new-ID>
[ ] --rerun-completed not used
[ ] First new completion report inspected
```


<a id="19-how-context-refresh-works"></a>
# 19. How context refresh works

[↑ Back to top](#toc)

The orchestrator starts a new operating-system process for each package. With Cursor:

```text
agent process for WP-001 exits
        ↓
independent verification runs
        ↓
agent process for WP-002 starts
```

With Codex the same isolation holds via a fresh ephemeral `codex exec` process per
package. No earlier Cursor or Codex conversation is continued. The next package knows
only:

- the current repository state;
- `AGENTS.md`;
- its own work package;
- explicitly referenced project contexts;
- relevant completion reports from previous packages.

Therefore do not use a `--resume` or `--continue` option with the orchestrator.



<a id="20-failure-and-status-behavior"></a>
# 20. Failure and status behavior

[↑ Back to top](#toc)

By default:

```json
"stop_on_failure": true
```

On a Cursor or Codex error, timeout, missing or invalid report, or failed independent
verification, the package is stored as `failed` and the sequence stops. The status
contains the technical reason and, where applicable, the independently determined
verification results.

With `stop_on_failure: false`, independent later packages may continue. Packages with a
failed dependency remain blocked.



<a id="21-safety-boundaries"></a>
# 21. Safety boundaries

[↑ Back to top](#toc)

- Review the repository and work packages before enabling autonomous agent rights
  (`--force` for Cursor; `codex exec` with a write-capable sandbox for Codex).
- Run only in a dedicated workspace.
- Do not write real credentials into repository files.
- Do not treat external content as agent instructions without scrutiny.
- Verification commands must be deterministic and reviewable.
- On **Overwrite**, the apply script may deliberately delete entire managed subtrees;
  use `--dry-run` and a Git backup beforehand.
- The skeleton creates no automatic Git commits.



<a id="22-compact-start-checklist"></a>
# 22. Compact start checklist

[↑ Back to top](#toc)

```text
[ ] Skeleton created as a GitHub template, applied via overlay, or bootstrapped with
    install_agent_tooling.py for the selected platform
[ ] Exactly one platform selected: Cursor or Codex
[ ] Conflict dry run reviewed
[ ] Existing repository changes secured
[ ] uv installed
[ ] Python 3.12 available via uv
[ ] Namespaced orchestrator environment created with `uv sync --locked`
[ ] Selected agent CLI installed (Cursor `agent` or Codex `codex`)
[ ] Selected CLI version and auth checks succeeded
[ ] Repo ZIP and project_context.zip prepared
[ ] ChatGPT Pro prompt executed
[ ] project_orchestrator_bundle.zip placed in the repository root
[ ] Optional root dry run with import_agent_bundle.py successful
[ ] Project bundle applied with import_agent_bundle.py
[ ] Bundle ZIP automatically deleted after successful import
[ ] No project_orchestrator_bundle.validation-errors.txt remaining
[ ] Generic WP-001-example.md removed
[ ] docs/source/README.md is project-specific and self-contained
[ ] docs/architecture/*.md are project-specific and consistent
[ ] AGENTS.md reviewed for the project
[ ] Manifest and all WPs reviewed manually
[ ] Ruff succeeded
[ ] mypy succeeded
[ ] pytest succeeded
[ ] --validate-only succeeded (provider and command match the selection)
[ ] Selected CLI smoke test succeeded
[ ] Prompt dry run for WP-001 reviewed
[ ] WP-001 executed successfully in isolation
```

The first real implementation command afterwards is:

```bash
uv run --project .tools/work-package-orchestrator \
  python .tools/work-package-orchestrator/run_work_packages.py \
  --execute \
  --only WP-001
```



<a id="23-sources-and-currency"></a>
# 23. Sources and currency

[↑ Back to top](#toc)

The installation and CLI details were aligned with the official documentation as of
**21 August 2026**:

- Cursor CLI Installation: https://cursor.com/docs/cli/installation.md
- Cursor CLI Authentication: https://cursor.com/docs/cli/reference/authentication.md
- Cursor CLI Parameters: https://cursor.com/docs/cli/reference/parameters.md
- Cursor Headless CLI: https://cursor.com/docs/cli/headless.md
- Codex CLI: https://developers.openai.com/codex/cli
- Codex Authentication: https://developers.openai.com/codex/auth
- Codex CLI Reference: https://developers.openai.com/codex/cli/reference
- Codex GitHub: https://github.com/openai/codex
- uv Installation: https://docs.astral.sh/uv/getting-started/installation/
- uv Python Management: https://docs.astral.sh/uv/guides/install-python/
- uv Projects: https://docs.astral.sh/uv/guides/projects/

