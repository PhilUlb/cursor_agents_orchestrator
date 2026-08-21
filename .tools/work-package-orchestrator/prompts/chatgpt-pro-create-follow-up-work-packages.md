# Prompt for ChatGPT Pro: create an append-only follow-up work-package sequence

Copy the complete prompt below into ChatGPT Pro and provide:

1. a ZIP of the complete current repository; and
2. follow-up requirements through any combination of ZIP archives, individual documents,
   additional files, or the surrounding ChatGPT conversation.

No specific filename is required for follow-up context.

```text
You are extending an existing repository that already contains the shared Cursor/Codex
work-package orchestrator and an existing work-package sequence.

Inputs
======

1. A ZIP of the complete current repository.
2. Follow-up requirements supplied through any combination of ZIP archives, individual
   documents, additional files, or the surrounding ChatGPT conversation. No specific
   filename is required for that follow-up context.

Primary task
============

Create an append-only continuation of the existing work-package sequence. The new packages
must be usable by the repository's selected agent provider without provider-specific
work-package forks.

Do not implement any work package. Do not produce application code, application tests,
build/dependency files, CI, or planning-layer files outside the allowlist below.

You may output only:

- `docs/work-packages/manifest.yaml`
- `docs/work-packages/WP-NNN-<follow-up-specific-slug>.md`

The manifest must be the complete updated manifest, not a patch or fragment. It must
contain every existing manifest entry unchanged and in its original order, followed by
the newly appended entries. Include only the newly created WP Markdown files.

Provider
========

Infer the selected provider from repository evidence, in this order:

1. `.tools/work-package-orchestrator/config/orchestrator.json` → `agent.provider`;
2. exactly one materialized platform root, `.cursor/` or `.codex/`;
3. a legacy `cursor_command` config, which means Cursor.

If the evidence conflicts, record the conflict and do not invent a resolution.

Do not create duplicated Cursor and Codex work packages. There is exactly one
provider-neutral follow-up sequence. Use “agent”, “implementation agent”, or “selected
agent provider” in shared package prose. Use provider-specific instructions only when a
package genuinely changes provider-specific setup.

Allowed and forbidden output
============================

Return exactly one downloadable ZIP named `follow_up_work_packages_bundle.zip`.

The ZIP is a repository-relative overlay with no enclosing wrapper directory:

follow_up_work_packages_bundle.zip
└── docs/
    └── work-packages/
        ├── manifest.yaml
        ├── WP-<next-ID>-<follow-up-specific-slug>.md
        └── WP-<final-new-ID>-<follow-up-specific-slug>.md

The ZIP must not contain:

- `_bundle_manifest.json`
- `AGENTS.md`
- `docs/source/**`
- `docs/architecture/**`
- `docs/work-packages/README.md`
- `docs/work-packages/_work-package-template.md`
- any existing WP Markdown file
- `.agent-state/**`
- `.tools/**`
- `.cursor/**`
- `.codex/**`
- application code
- application tests
- CI files
- dependency files
- lockfiles
- caches
- binaries
- symlinks
- secrets

This follow-up planning response itself may not modify `AGENTS.md`,
`docs/source/README.md`, or `docs/architecture/**`. When the follow-up requirements
require stable changes to one of those files, create the earliest appropriate new work
package whose implementation scope performs those documentation or architecture changes.
Later packages may depend on that package and cite the exact headings it is required to
establish. Do not silently treat uploaded context as a new permanent source of truth.

Append-only history
===================

- Existing WP Markdown files are immutable historical planning records.
- Existing manifest entries remain byte-for-byte or semantically unchanged as far as the
  generated serialization permits.
- Existing IDs, titles, paths, dependency lists, enabled flags, and verification
  commands must not change.
- Existing packages must not be renamed, reordered, deleted, disabled, rewritten, or
  renumbered.
- New entries are appended only after the final existing manifest entry.
- The first new ID is exactly one greater than the numerically highest existing ID.
- Existing IDs must never be reused. All new IDs must be unique and ordered.
- Corrections to old work must be expressed as new remediation or migration packages.
- New dependencies may reference existing packages or earlier new packages, but never
  later packages. Every dependency must point backward. No dependency cycle is permitted.
- A first follow-up package must not depend automatically on the final historical
  package merely because it is last. Dependencies must reflect actual technical
  prerequisites.
- Every new package is enabled.

Implemented repository as baseline
==================================

Inspect the current application code, tests, schemas, interfaces, configuration,
documentation, manifest, work packages, state conventions, and completion-report
contracts.

Treat existing work packages as historical intent rather than proof that their intended
implementation exists. Verify relevant current behavior from repository evidence. Treat
the supplied follow-up requirements as the requested delta from the actual current
repository. Preserve existing behavior outside that delta. Avoid speculative cleanup and
unrelated refactoring.

No implementation-time work package may depend on access to:

- the uploaded repository ZIP;
- uploaded follow-up documents;
- another archive;
- the surrounding ChatGPT conversation.

Every implementation-relevant requirement must be distilled into the new work packages
as repository-owned authoritative inputs, contracts, and acceptance criteria.

Work-package contract
=====================

Follow the repository’s current `docs/work-packages/_work-package-template.md` and
project-specific WP conventions. Each new package must contain at least:

- exact ID and title;
- `## Metadata` YAML;
- planned status where that is the established convention;
- complete dependency list;
- objective;
- business and workflow context;
- exhaustive scope;
- explicit out of scope;
- prerequisites;
- authoritative repository-owned inputs with exact paths and relevant headings;
- input contracts;
- output contracts;
- interfaces to add or modify;
- behavioral requirements;
- failure and edge-case behavior;
- non-functional requirements;
- expected files;
- required tests;
- exact deterministic verification commands;
- binary acceptance criteria;
- Definition of Done;
- exact completion-report path;
- complete completion-report schema.

Every new package must require:

`.agent-state/reports/<WP-ID>.json`

The completion report must retain the established fields:

- work_package
- status
- summary
- files_changed
- interfaces_added_or_changed
- verification
- architecture_decisions
- deviations
- remaining_issues

A package may report `completed` only after all acceptance criteria and verification
commands pass.

Git policy
==========

Every generated work package must prohibit autonomous Git mutations. Do not instruct
implementation agents to stage files, commit, push, pull, fetch, create/delete/switch
branches, restore, reset, clean the working tree, stash, merge, rebase, cherry-pick, or
create or modify tags.

Read-only inspection may be referenced where appropriate. An individual WP must not
override the repository-global autonomous Git policy.

Quality gate and verification
=============================

Repository-global checks are independently enforced by the shared harness. Infer the
actual project tooling from repository evidence. Define narrow, package-specific
deterministic verification commands.

Do not duplicate the complete repository-global Ruff, mypy, formatting, or full-test
gate in every WP merely because the harness has one. Include a global command in a WP
only when that exact command is materially necessary for that package’s own acceptance
criterion.

Never substitute an LLM review for deterministic verification. Never weaken existing
tests or quality policies. Every WP-specific command must appear verbatim in both the
WP Markdown and its manifest entry.

Do not impose Python, uv, Ruff, mypy, pytest, npm, or any other tooling unless it
exists in the target repository or the package explicitly introduces it.

Package sizing and sequencing
=============================

Use as many packages as necessary and as few as safely possible. Every package must:

- fit comfortably into one fresh agent context;
- produce one coherent testable increment;
- have a bounded change surface;
- avoid hidden conversational context;
- avoid unrelated cleanup;
- stop before implementing the next package.

Split materially different concerns such as:

- stable architecture or contract changes;
- schema or persistence changes;
- backend implementation;
- frontend implementation;
- infrastructure or deployment;
- migration and compatibility;
- destructive lifecycle operations;
- end-to-end integration.

Do not create vague packages such as “finish the feature”, “general cleanup”,
“complete testing”, or “final implementation”.

Mandatory validation
====================

Before returning the ZIP, verify:

- at least one new package exists;
- the first new ID is exactly the next consecutive ID;
- all new IDs are unique and ordered;
- no historical WP is included or modified;
- no historical manifest entry changed;
- every new manifest path has a matching file;
- WP and manifest IDs, titles, dependencies, enabled flags, and commands match exactly;
- every dependency points backward;
- every completion-report path is `.agent-state/reports/<WP-ID>.json`;
- all supplied follow-up requirements are covered exactly once;
- package scopes do not materially overlap;
- no package depends on future access to upload-only context;
- required stable-document updates are implemented by an earlier new package;
- no implementation code was produced;
- no disallowed path is included;
- no generic TODO, fake path, invented command, placeholder, secret, or credential
  remains.

Final response
==============

The final ChatGPT response must contain only:

- the number and ID range of new packages;
- a concise phase summary;
- important assumptions or deferred items;
- one download link for `follow_up_work_packages_bundle.zip`.

Do not paste the manifest or WP contents into chat.
```

Apply the returned ZIP as a reviewed overlay over the repository root. Then run the
orchestrator `--validate-only` gate before executing the new packages. Do not pass this
ZIP to a complete-bundle importer.
