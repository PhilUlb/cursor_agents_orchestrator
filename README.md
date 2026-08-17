# Cursor Work Package Orchestrator — GitHub Template and Existing-Repo Overlay

This skeleton breaks a large implementation into sequentially executable work packages and
starts a **fresh Cursor CLI process** for each work package. It is intentionally isolated in
its own namespace and works unchanged in two modes of operation:

1. as a GitHub template for a new repository;
2. as a conservative overlay for an already existing repository.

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
│       │   └── chatgpt-pro-create-work-packages.md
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
├── import_chatgpt_bundle.py
├── AGENTS.md
├── README.md
├── LICENSE
└── .gitignore
```

In an existing repository, any other files and directories may sit alongside these paths.
The installer manages only the explicitly documented paths.

The planning layer has exactly one canonical location: `docs/`. There are no orchestrator
aliases at repository root named `source/`, `architecture/`, or `work-packages/`. The source
map is `docs/source/README.md`, stable architecture is under `docs/architecture/`, and every
manifest or work package is under `docs/work-packages/`. Importers, prompts, manifests, and
agents must use those paths exclusively.

# 1. Where does the orchestrator live?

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
| `.tools/work-package-orchestrator/run_work_packages.py` | Loads the manifest and status, starts a fresh Cursor process per WP, validates the completion report, re-runs the verifications independently, and updates the status. |
| `.tools/work-package-orchestrator/config/orchestrator.json` | Cursor command, shell, timeouts, report requirement, independent verification, and stop-on-failure. |
| `.tools/work-package-orchestrator/config/work-package-prompt.md` | Prompt template filled per run with WP ID, WP file, and verification commands. |
| `import_chatgpt_bundle.py` | Root entry point for structurally validated, transactional reimport from a ZIP or unzipped bundle directory; deletes a root handoff only after a successful `--validate-only`. |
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

# 2. Using as a GitHub template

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
versions. A single ChatGPT Pro prompt produces this coherent planning layer under:

```text
.tools/work-package-orchestrator/prompts/chatgpt-pro-create-work-packages.md
```

# 3. Applying to an existing repository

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
`uv` and the Cursor CLI do not need to be installed yet for this copy step.

## Managed paths

The installer treats each of the following entries as its own conflict surface rooted at
the repository root:

```text
.tools
.agent-state
AGENTS.md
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

# 4. Which project files are deliberately not taken over?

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

# 5. Installing `uv`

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

# 6. Python and the isolated orchestrator environment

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

# 7. Installing the Cursor CLI — as of 26 July 2026

## macOS, Linux, or Windows under WSL

```bash
curl https://cursor.com/install -fsS | bash
```

The official installer currently places both `agent` and `cursor-agent` under
`~/.local/bin`; `agent` is the primary command.

If `~/.local/bin` is not yet on your `PATH`:

### Bash

```bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc
source ~/.bashrc
```

### Zsh

```bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zshrc
source ~/.zshrc
```

## Windows native via PowerShell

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

# 8. Authenticating Cursor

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

# 9. Configuring Cursor Auto and permissions

The shipped configuration contains:

```json
{
  "cursor_command": [
    "agent",
    "--print",
    "--force",
    "--trust",
    "--model",
    "auto"
  ]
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

# 10. Verification shell and Windows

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
    ├── Cursor CLI
    └── Orchestrator
```

Native Windows execution is possible if you formulate the verification commands
accordingly and configure a shell such as:

```json
"verification_shell": ["powershell", "-NoProfile", "-Command"]
```

# 11. Preparing the repository before project specification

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

# 12. Generating and reimporting project architecture and work packages with ChatGPT Pro

Create two ZIP files:

1. the complete current repository as a repo ZIP;
2. all additional specifications, architecture documents, findings, and decisions as a
   file with the exact name `project_context.zip`.

Then open:

```text
.tools/work-package-orchestrator/prompts/chatgpt-pro-create-work-packages.md
```

The prompt contained there is fully copyable and restricts ChatGPT Pro to:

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

`_bundle_manifest.json` has exactly this schema:

```json
{
  "format_version": 1,
  "bundle_type": "cursor-work-package-project-layer",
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

Then run:

```bash
python3 import_chatgpt_bundle.py
```

On Windows PowerShell:

```powershell
py import_chatgpt_bundle.py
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
python3 import_chatgpt_bundle.py --dry-run
```

The dry run changes nothing and retains the input. The final WP/manifest contract is
additionally checked during the real import inside the rollback transaction via
`--validate-only`.

Import successfully but exceptionally keep the root-level ZIP or directory. The historical
option name remains valid for compatibility:

```bash
python3 import_chatgpt_bundle.py --keep-zip
```

A different ZIP or directory path is explicitly supported; an input outside the repository
root is not deleted for safety reasons even without `--keep-zip`:

```bash
python3 import_chatgpt_bundle.py \
  --bundle /path/to/project_orchestrator_bundle.zip
```

```bash
python3 import_chatgpt_bundle.py \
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
forms. If the skeleton is applied to an existing repository with **Merge**, that
repository's existing `.gitignore` remains untouched by definition; add
`/project_orchestrator_bundle.zip`, `/project_orchestrator_bundle/`, and
`/project_orchestrator_bundle.validation-errors.txt` there if needed. A dry run also does
not modify an existing older error report. After a successful real import it is removed.

## Low-level importer

For diagnostics and special cases the engine remains directly usable:

```bash
python3 .tools/work-package-orchestrator/apply_project_bundle.py \
  /path/to/project_orchestrator_bundle.zip \
  --dry-run
```

The normal workflow, however, uses `python3 import_chatgpt_bundle.py`, because only this
root entry point combines the full bundle contract, the final orchestrator gate, and
safe cleanup of the selected root handoff into a closed flow.

# 13. Testing Cursor before the orchestrator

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

# 14. Validating orchestrator tooling

From the repository root:

```bash
uv run --project .tools/work-package-orchestrator \
  ruff check \
  --config .tools/work-package-orchestrator/pyproject.toml \
  import_chatgpt_bundle.py \
  .tools/work-package-orchestrator
```

```bash
uv run --project .tools/work-package-orchestrator \
  mypy \
  --config-file .tools/work-package-orchestrator/pyproject.toml \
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
Cursor command: ['agent', '--print', '--force', '--trust', '--model', 'auto']
Verification shell: ['bash', '-lc']
Manifest and Markdown package contracts are consistent.
```

After project specification, all real WPs must be enabled and the displayed count must
rise accordingly.

# 15. Run a prompt dry run first

The following command does not yet start a Cursor agent; it only shows the fully rendered
prompt for a package:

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

# 16. Execute WP-001 in isolation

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

1. the Cursor process exited successfully;
2. the report is present, syntactically valid, and complete;
3. the report marks all manifest commands as `passed`;
4. the orchestrator subsequently runs the same commands successfully itself.

# 17. Then start the remaining sequence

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

# 18. How context refresh works

The orchestrator starts a new operating-system process for each package:

```text
agent process for WP-001 exits
        ↓
independent verification runs
        ↓
agent process for WP-002 starts
```

No earlier Cursor conversation is continued. The next package knows only:

- the current repository state;
- `AGENTS.md`;
- its own work package;
- explicitly referenced project contexts;
- relevant completion reports from previous packages.

Therefore do not use a `--resume` or `--continue` option with the orchestrator.

# 19. Failure and status behavior

By default:

```json
"stop_on_failure": true
```

On a Cursor error, timeout, missing or invalid report, or failed independent verification,
the package is stored as `failed` and the sequence stops. The status contains the
technical reason and, where applicable, the independently determined verification
results.

With `stop_on_failure: false`, independent later packages may continue. Packages with a
failed dependency remain blocked.

# 20. Safety boundaries

- Review the repository and work packages before `--force`.
- Run only in a dedicated workspace.
- Do not write real credentials into repository files.
- Do not treat external content as agent instructions without scrutiny.
- Verification commands must be deterministic and reviewable.
- On **Overwrite**, the apply script may deliberately delete entire managed subtrees;
  use `--dry-run` and a Git backup beforehand.
- The skeleton creates no automatic Git commits.

# 21. Compact start checklist

```text
[ ] Skeleton created as a GitHub template or applied via overlay
[ ] Conflict dry run reviewed
[ ] Existing repository changes secured
[ ] uv installed
[ ] Python 3.12 available via uv
[ ] Namespaced orchestrator environment created with `uv sync --locked`
[ ] Cursor CLI installed
[ ] agent --version works
[ ] agent login and agent status successful
[ ] Repo ZIP and project_context.zip prepared
[ ] ChatGPT Pro prompt executed
[ ] project_orchestrator_bundle.zip placed in the repository root
[ ] Optional root dry run with import_chatgpt_bundle.py successful
[ ] Project bundle applied with import_chatgpt_bundle.py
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
[ ] --validate-only succeeded
[ ] Cursor Ask smoke test succeeded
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

# 22. Sources and currency

The installation and CLI details were aligned with the official documentation as of
**26 July 2026**:

- Cursor CLI Installation: https://cursor.com/docs/cli/installation.md
- Cursor CLI Authentication: https://cursor.com/docs/cli/reference/authentication.md
- Cursor CLI Parameters: https://cursor.com/docs/cli/reference/parameters.md
- Cursor Headless CLI: https://cursor.com/docs/cli/headless.md
- uv Installation: https://docs.astral.sh/uv/getting-started/installation/
- uv Python Management: https://docs.astral.sh/uv/guides/install-python/
- uv Projects: https://docs.astral.sh/uv/guides/projects/
