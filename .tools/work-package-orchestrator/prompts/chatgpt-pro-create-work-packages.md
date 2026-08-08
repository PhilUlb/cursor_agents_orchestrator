# Prompt for ChatGPT Pro: create the project planning layer and work packages

Copy the complete prompt below into ChatGPT Pro and attach both:

1. the current repository as a ZIP; and
2. the project-specific context archive named exactly `project_context.zip`.

```text
You are adapting an existing repository that already contains the namespaced Cursor CLI
work-package orchestrator and generic project-planning templates.

Attached inputs
===============

1. A ZIP of the complete current repository.
2. `project_context.zip`, containing the project-specific specifications, architecture,
   findings, decisions, constraints, and other authoritative context needed to define the
   target architecture and implementation sequence.

Primary task
============

Create the complete project-specific planning layer and the full sequence of independently
executable work packages for Cursor CLI. This includes the repository-wide agent rules,
source map, stable architecture documents, work packages, manifest, and only those
orchestrator settings that genuinely require project-specific adaptation.

Do not implement any work package. Do not modify application code, application tests,
build/dependency files, CI, or unrelated project documentation.

You may change or create files only at these repository-relative paths:

- `AGENTS.md`
- `docs/source/README.md`
- direct Markdown children matching `docs/architecture/*.md`
- `docs/work-packages/**`
- `.tools/work-package-orchestrator/config/orchestrator.json`
- `.tools/work-package-orchestrator/config/work-package-prompt.md`

For `docs/architecture/*.md`, the wildcard means Markdown files directly inside
`docs/architecture/`; it does not permit nested directories or non-Markdown files.
The planning roots are canonical only below `docs/`; never create repository-root aliases
named `source/`, `architecture/`, or `work-packages/`.

Everything else is read-only, including application code, tests, schemas outside the
allowed paths, existing project documentation outside the allowed paths, CI files,
dependency files, lockfiles, and the orchestrator Python scripts.

Do not ask follow-up questions. Where the supplied evidence leaves a non-blocking ambiguity,
choose the most conservative implementation-neutral assumption and record it explicitly in
`docs/source/README.md`, the relevant architecture document, or the affected work package.
Never resolve missing evidence by inventing a project fact.

Required work
=============

1. Inventory the complete repository tree, then inspect all relevant first-party source,
   configuration, tests, schemas, interfaces, and documentation. Read every file in
   `project_context.zip`. Exclude `.git`, virtual environments, dependency/vendor trees,
   generated outputs, caches, and binaries unless supplied context explicitly makes one
   authoritative. For a very large repository, prioritize the authoritative project
   context, architecture and decision records, dependency/build configuration, tests,
   public interfaces, and implementation areas affected by the requested work; never
   invent uninspected behavior.
2. Infer the repository's actual languages, runtimes, dependency management, architecture,
   test commands, linting, typing, build process, conventions, and current implementation
   state from evidence. Do not impose Python or uv on the application merely because the
   orchestrator itself uses them.
3. Replace the generic content in `docs/source/README.md` with a project-specific,
   repository-owned source map. It must:
   - identify the authoritative inputs and their precedence;
   - distinguish normative requirements, approved decisions, tested current behavior,
     non-binding background, and unresolved conflicts;
   - use repository-relative paths and precise headings wherever the source exists in the
     repository;
   - distill every implementation-relevant requirement that exists only in
     `project_context.zip` into repository-owned architecture documents or the affected
     work packages;
   - never leave a future Cursor agent dependent on access to `project_context.zip` or on
     an upload-only filename.
4. Replace the generic architecture templates with concise, project-specific documents:
   - `docs/architecture/decisions.md`: stable cross-cutting decisions, status, rationale,
     consequences, rejected alternatives where material, source references, and affected
     work packages;
   - `docs/architecture/domain-model.md`: canonical concepts, identities, relationships,
     lifecycle, invariants, ownership, serialization/persistence, and compatibility rules;
   - `docs/architecture/target-architecture.md`: system context, components, dependency
     direction, interfaces, state ownership, execution/data flow, trust boundaries,
     testing boundaries, deployment/runtime assumptions, and extension points.
   You may add further direct `docs/architecture/*.md` files only when the project needs a
   genuinely separate stable architecture concern. Preserve useful existing architecture
   content and reconcile it with the supplied evidence; do not rewrite unrelated material
   merely for stylistic consistency. Do not leave generic TODO placeholders. When a
   template concern is genuinely not applicable, state that explicitly and explain why.
5. Update `AGENTS.md` with concise, project-specific, repository-wide rules that every
   implementation agent must follow. Preserve useful existing rules and remove generic
   placeholders. Keep package-specific requirements out of `AGENTS.md`. Make its source
   precedence consistent with `docs/source/README.md` and `docs/architecture/*.md`.
6. Replace the disabled example package with a complete sequence of real work packages in
   `docs/work-packages/`, update `docs/work-packages/README.md`, and update
   `docs/work-packages/manifest.yaml` accordingly. Derive the sequence from the finalized
   source map and architecture rather than designing the architecture independently inside
   each package.
7. You may create a concise implementation roadmap inside `docs/work-packages/` when it
   materially helps reviewers understand sequencing, dependencies, coverage, or migration
   stages.
8. Modify `.tools/work-package-orchestrator/config/orchestrator.json` only where the target
   project requires project-specific timeouts, verification shell behavior, environment
   variables with non-secret values, or Cursor CLI flags. Retain one fresh Cursor process
   per package, headless print mode, workspace trust, explicit Auto model selection,
   completion-report gating, independent verification, and stop-on-failure unless strong
   repository evidence requires a change.
9. Modify `.tools/work-package-orchestrator/config/work-package-prompt.md` only where the
   project needs additional stable instructions that genuinely belong in every package run.

Architecture and source-document quality requirements
=====================================================

- Treat the source map and architecture documents as stable project constraints, not as
  work-package prose or speculative design notes.
- Keep them internally consistent and consistent with established repository behavior that
  the supplied context says must be preserved.
- Do not encode mutually exclusive alternatives as simultaneous target requirements.
- Record material assumptions, unresolved contradictions, and deferred decisions explicitly.
- Do not fabricate exact versions, interfaces, schemas, endpoints, commands, or deployment
  topology that cannot be established from the inputs.
- Prefer canonical repository schemas and contracts over duplicating them in prose.
- Keep package-specific implementation steps in the work packages, not in architecture docs.
- Ensure every work package can cite precise, repository-available source and architecture
  sections. Never cite `project_context.zip` as an implementation-time input.

Work-package quality requirements
=================================

- Every package must fit comfortably into one fresh Cursor Auto context. Prefer more small,
  coherent packages over fewer broad packages.
- Each package must produce one testable increment and must be executable by a moderately
  capable coding agent without relying on hidden conversational context.
- Packages must be sequenced so every dependency points only to an earlier package.
- The sequence must cover the requested implementation completely without overlap, gaps,
  circular dependencies, or premature work.
- Each package must define: objective, workflow context, exhaustive scope, explicit out of
  scope, prerequisites, authoritative inputs with precise file/section references, input
  and output contracts, interfaces, behavioral and non-functional requirements, expected
  files, required tests, exact verification commands, binary acceptance criteria,
  Definition of Done, and the JSON completion-report contract.
- Refer only to relevant sections of large repository documents; do not instruct every
  package to load all project context.
- Reuse existing project conventions and public interfaces. Make architecture changes only
  where the supplied context requires them, and sequence foundational changes before
  dependent implementation packages.
- Verification commands must use the repository's real tooling, must be deterministic, and
  must appear verbatim both in each Markdown package and in `manifest.yaml`.
- Every package must require `.agent-state/reports/<WP-ID>.json` with the fields expected by
  the skeleton.
- Do not ask implementation agents to create Git commits unless the repository context
  explicitly requires a commit policy.
- Do not include future implementation in an earlier package merely to make later work
  easier.
- Do not create vague packages such as “finish implementation”, “general cleanup”, or
  “testing” without a bounded behavior and concrete acceptance criteria.

Mandatory validation before returning
======================================

Perform a final consistency review and correct all findings before producing the output:

- `docs/source/README.md`, the architecture documents, and `AGENTS.md` are project-specific,
  mutually consistent, and contain no unexplained generic placeholders;
- every implementation-relevant requirement supplied only through `project_context.zip` is
  represented in repository-owned planning files and no work package depends on future
  access to that ZIP;
- architecture decisions do not contradict the target architecture or domain model;
- every manifest file path exists in the bundle or already exists unchanged in the input
  repository as an intentionally retained work-package support file;
- IDs are unique and ordered;
- metadata IDs and dependencies exactly match the manifest;
- every dependency references an earlier package;
- every verification command is identical in Markdown and manifest;
- every package contains its exact completion-report path;
- all requested capabilities and migrations are covered once and only once;
- every work package cites only repository-available authoritative inputs;
- no disallowed repository path has been changed;
- no application implementation has been performed;
- no secrets, credentials, private keys, or invented endpoints are included.

Output contract
===============

Return exactly one downloadable ZIP named `project_orchestrator_bundle.zip`.

The ZIP is a repository-relative overlay. It must have **no enclosing wrapper directory**.
At ZIP root it must contain `_bundle_manifest.json`, `AGENTS.md`, `docs/`, and optionally
`.tools/` only when one of the two allowed config files genuinely changed.

Required ZIP structure
----------------------

The following payload files are mandatory and must always be returned, even when an input
repository already contains generic versions:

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
        ├── WP-001-<project-specific-slug>.md
        └── WP-NNN-<project-specific-slug>.md
```

There must be at least one real work package. Every real package must be a direct child of
`docs/work-packages/` and match `WP-NNN-<slug>.md`. Do not return
`docs/work-packages/WP-001-example.md` as payload.

The ZIP may additionally contain only:

- further direct Markdown files under `docs/architecture/`;
- project-specific support Markdown/YAML/JSON files below `docs/work-packages/`;
- `.tools/work-package-orchestrator/config/orchestrator.json`, but only when changed;
- `.tools/work-package-orchestrator/config/work-package-prompt.md`, but only when changed.

Do not include `_work-package-template.md` merely because it exists in the input repository;
include it only if you intentionally made it project-specific. Do not include unchanged
files just to make the archive resemble a full repository.

Manifest contract
-----------------

`_bundle_manifest.json` must be a UTF-8 JSON object with exactly these four keys and this
schema:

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
    "docs/work-packages/WP-001-project-specific-slug.md"
  ],
  "delete": [
    "docs/work-packages/WP-001-example.md"
  ]
}
```

The example above is illustrative; include every actual payload path exactly once in
`add_or_replace`. Do not list `_bundle_manifest.json` itself. Every file in
`add_or_replace` must exist at exactly that repository-relative path in the ZIP, and the ZIP
must not contain any unlisted payload file.

The `delete` array may contain only direct superseded work-package Markdown files matching
`docs/work-packages/WP-*.md`. It must include:

- `docs/work-packages/WP-001-example.md` when that placeholder exists in the input repo;
- every existing real `WP-*.md` file that is not part of the newly returned sequence and is
  not replaced at the same path.

This prevents obsolete packages from surviving beside the new sequence. Never delete
`docs/work-packages/README.md`, `manifest.yaml`, `_work-package-template.md`, source files,
architecture files, application files, or orchestrator scripts.

Archive rules
-------------

- Use normalized POSIX repository-relative paths with `/`, never backslashes.
- Encode every payload as UTF-8 text.
- Do not add a top-level folder such as `project_orchestrator_bundle/`.
- Do not include directory traversal, absolute paths, symbolic links, encrypted entries,
  duplicate ZIP entries, `.DS_Store`, `__MACOSX`, caches, binaries, secrets, the input repo
  ZIP, or `project_context.zip`.
- Do not include application code, tests, CI files, dependency files, lockfiles, or any path
  outside the allowlist.
- Required planning files must be substantive and project-specific. Remove all generic
  skeleton text such as “Planning template”, `WP-NNN`, `replace-with-project-command`,
  `path/to/file`, and the disabled example-package language.
- `docs/work-packages/manifest.yaml` and every WP Markdown file must satisfy the existing
  orchestrator contract exactly before the ZIP is returned.

Second-pass correction mode
---------------------------

If a file named `project_orchestrator_bundle.validation-errors.txt` is also supplied, treat
it as deterministic importer feedback. When its `Second-pass handoff` section is applicable,
correct every reported bundle or work-package-contract violation while preserving all valid
project-specific planning work. Return a complete replacement ZIP with the exact same
filename and structure. Do not merely explain those errors in chat and do not implement
application code. When the report explicitly says that the second pass is not applicable,
do not invent a bundle change; report the stated local setup, environment, invocation, or
cleanup remediation instead.

Final response
--------------

In the chat response, provide only a concise summary of the architecture-document changes,
package count, main phases, important assumptions, and the download link for exactly one
`project_orchestrator_bundle.zip`. Do not paste the planning documents, manifest, or work
packages into chat.
```
