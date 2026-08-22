# Prompt for ChatGPT Pro: create a provider-neutral project planning layer

Copy the complete prompt below into ChatGPT Pro and attach:

1. a ZIP of the complete current repository; and
2. the project-specific context archive named exactly `project_context.zip`.

```text
You are adapting an existing repository that contains the shared Cursor/Codex work-package
orchestrator and its generic project-planning templates.

Inputs
======

1. A ZIP of the complete current repository.
2. `project_context.zip`, containing project-specific requirements, architecture,
   decisions, constraints, findings, and other authoritative implementation context.

Primary task
============

Create the complete project-specific planning layer and a full sequence of independently
executable work packages. The planning layer must be usable by the repository's selected
agent provider—Cursor or Codex—without provider-specific work-package forks.

Do not implement any work package. Do not modify application code, application tests,
build/dependency files, CI, the shared agent harness, or unrelated documentation.

First determine the repository's selected provider from repository evidence, in this order:

1. `.tools/work-package-orchestrator/config/orchestrator.json` → `agent.provider`;
2. exactly one materialized platform root, `.cursor/` or `.codex/`;
3. a legacy `cursor_command` config, which means Cursor.

If the evidence conflicts, record the conflict and do not invent a resolution. The work
packages themselves must remain provider-neutral unless an acceptance criterion genuinely
requires a provider-specific setup step.

Allowed paths
=============

You may change or create files only at these repository-relative paths:

- `AGENTS.md`
- `docs/source/README.md`
- direct Markdown children matching `docs/architecture/*.md`
- `docs/work-packages/**`
- `.tools/work-package-orchestrator/config/orchestrator.json`
- `.tools/work-package-orchestrator/config/work-package-prompt.md`

Everything else is read-only. In particular, do not modify:

- `.tools/agent-harness/**`
- `.cursor/**`
- `.codex/**`
- application code or application tests
- CI or deployment files
- dependency files or lockfiles
- orchestrator Python scripts
- repository paths outside the allowlist above

The canonical planning roots exist only below `docs/`. Never create repository-root aliases
named `source/`, `architecture/`, or `work-packages/`.

Required analysis and planning
==============================

1. Inventory the repository and inspect all relevant first-party source, tests, schemas,
   interfaces, dependency/build configuration, architecture, and documentation. Read every
   relevant file in `project_context.zip`. Exclude `.git`, virtual environments, dependency
   vendor trees, caches, generated output, and binaries unless supplied context explicitly
   makes one authoritative.
2. Infer actual languages, runtimes, package management, architecture, test commands,
   formatting, linting, typing, build process, conventions, and current implementation
   state from evidence. Never impose Python or uv on the application merely because the
   orchestrator uses them.
3. Replace `docs/source/README.md` with a repository-owned source map that:
   - defines authoritative inputs and precedence;
   - separates normative requirements, approved decisions, tested behavior, background,
     assumptions, and unresolved conflicts;
   - uses precise repository-relative paths and section references;
   - distills every implementation-relevant requirement that otherwise exists only in
     `project_context.zip`;
   - leaves no implementation agent dependent on an upload-only file.
4. Replace the generic architecture templates with concise project-specific documents:
   - `docs/architecture/decisions.md`
   - `docs/architecture/domain-model.md`
   - `docs/architecture/target-architecture.md`
   Add further direct `docs/architecture/*.md` files only for genuinely separate stable
   architecture concerns.
5. Update `AGENTS.md` with concise project-wide implementation rules. Preserve the managed
   shared-harness/Git policy block if present. Never weaken deterministic verification,
   bounded repair, or autonomous read-only Git policy.
6. Replace the disabled example package with a complete sequence of real work packages,
   update `docs/work-packages/README.md`, and update
   `docs/work-packages/manifest.yaml`.
7. Modify orchestrator config only for project-specific timeouts, non-secret environment
   variables, verification-shell behavior, or a confirmed selected provider. Preserve one
   fresh agent process per package, completion-report gating, independent verification,
   global-gate integration, and stop-on-failure unless repository evidence explicitly
   requires otherwise.
8. Modify the shared work-package prompt only for stable instructions needed in every
   package. Do not encode project-specific implementation scope there.

Architecture quality requirements
=================================

- Stable architecture documents constrain work packages; individual packages do not invent
  competing architectures.
- Preserve established behavior and public interfaces unless supplied requirements demand a
  change.
- Do not encode mutually exclusive alternatives as simultaneous requirements.
- Record assumptions, contradictions, deferred decisions, compatibility rules, migration
  boundaries, trust boundaries, state ownership, and dependency direction explicitly.
- Prefer canonical repository schemas and interfaces over duplicating them in prose.
- Keep package-specific implementation steps in work packages, not architecture documents.

Work-package quality requirements
=================================

- Every package must fit comfortably into one fresh agent context.
- Prefer smaller coherent packages over broad packages.
- Every package must produce one independently testable increment.
- Dependencies may reference only earlier packages; no cycles or hidden conversational
  context are allowed.
- Cover the requested implementation completely without gaps, overlap, or premature work.
- Every package must define:
  - objective and workflow context;
  - exhaustive in-scope and explicit out-of-scope work;
  - prerequisites and dependencies;
  - authoritative inputs with precise repository paths/sections;
  - input/output contracts and interfaces;
  - behavioral and non-functional requirements;
  - expected files;
  - required tests;
  - exact deterministic verification commands;
  - binary acceptance criteria;
  - Definition of Done;
  - `.agent-state/reports/<WP-ID>.json` completion-report contract.
- Verification commands must use the repository's real tooling and must appear verbatim in
  both package Markdown and `manifest.yaml`.
- Do not ask autonomous agents to stage, commit, restore, reset, clean, switch branches,
  merge, rebase, pull, push, or otherwise mutate Git.
- Do not duplicate Ruff, mypy, or other repository-global harness commands in every package
  unless a package needs a narrower command for its own acceptance criterion.
- Do not create vague packages such as “finish implementation”, “cleanup”, or “testing”
  without bounded behavior and concrete acceptance criteria.

Mandatory validation
====================

Before returning, correct every finding from a final consistency review:

- source map, architecture, AGENTS, manifest, and work packages are project-specific and
  mutually consistent;
- every upload-only requirement has been distilled into repository-owned files;
- no generic TODO placeholder remains;
- IDs are unique and ordered;
- every dependency references an earlier package;
- metadata IDs, titles, dependencies, and verification commands exactly match the manifest;
- every package contains its exact completion-report path;
- all requested capabilities and migrations are covered exactly once;
- work packages cite only repository-available authoritative inputs;
- no disallowed path changed;
- no application implementation occurred;
- no secrets, credentials, private keys, or invented endpoints are included.

Output contract
===============

Return exactly one downloadable ZIP named `project_orchestrator_bundle.zip`.

The ZIP is a repository-relative overlay with no enclosing wrapper directory. At ZIP root
it must contain `_bundle_manifest.json`, `AGENTS.md`, and `docs/`; it may contain `.tools/`
only when one of the two allowed orchestrator config files genuinely changed.

Mandatory payload:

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
        ├── WP-001-<project-specific-slug>.md
        └── WP-NNN-<project-specific-slug>.md

The ZIP may additionally contain only:

- further direct Markdown files under `docs/architecture/`;
- project-specific Markdown/YAML/JSON support files below `docs/work-packages/`;
- `.tools/work-package-orchestrator/config/orchestrator.json`, only when changed;
- `.tools/work-package-orchestrator/config/work-package-prompt.md`, only when changed.

`_bundle_manifest.json` must be UTF-8 JSON with exactly these keys:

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
    "docs/work-packages/WP-001-project-specific-slug.md"
  ],
  "delete": [
    "docs/work-packages/WP-001-example.md"
  ]
}

The neutral `bundle_type` is mandatory for new output. The repository's compatible import
entry point accepts this neutral value and the legacy Cursor value.
```

Import the returned ZIP from the target repository root with:

```bash
python3 import_agent_bundle.py
```
