# Work Packages

Store one independently executable work package per Markdown file in this directory.
The manifest controls order, dependencies, activation, and deterministic verification.

The project-specific source map and stable architecture live under `docs/source/` and
`docs/architecture/`. Work packages should reference their precise sections rather than
reconstructing cross-cutting decisions independently.

Naming convention:

```text
WP-001-project-foundation.md
WP-002-domain-model.md
WP-003-first-vertical-slice.md
```

Rules:

- Each package must fit into one fresh Cursor CLI context.
- Each package must produce a coherent, testable increment.
- Dependencies must point only to earlier manifest entries.
- The `## Metadata` block must match the manifest exactly.
- Every manifest verification command must also appear verbatim in the package.
- Every package must require `.agent-state/reports/WP-NNN.json`.
- The included example is disabled and must be replaced before a real run.

Copy `_work-package-template.md` when creating a package. Do not execute
`WP-001-example.md` unchanged.
