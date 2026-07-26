# WP-NNN: Concise title

## Metadata

```yaml
id: WP-NNN
title: Concise title
status: planned
depends_on:
  - WP-000
```

## Objective

State the single externally meaningful outcome this package must achieve. Explain why it
exists, not merely which implementation activities will occur.

## Business and workflow context

Explain the relevant upstream inputs, downstream consumers, and where this increment sits
in the end-to-end workflow. Keep unrelated domain background out.

## Scope

- TODO

Provide an exhaustive list of behavior, code, schemas, tests, migrations, and
package-specific documentation that must be created or changed.

## Out of scope

- TODO

Name adjacent work that must not be implemented. Explicit exclusions prevent scope creep
and premature implementation of later packages.

## Prerequisites

- TODO

List required completed packages, existing modules, decisions, schemas, tools, and
repository state that the agent must verify before editing.

## Authoritative inputs

| Input | Location | Required sections | Purpose |
|---|---|---|---|
| Project source map | `docs/source/README.md` | `# Relevant heading` | Establishes authority and constraints |
| Target architecture | `docs/architecture/target-architecture.md` | `# Relevant heading` | Constrains the implementation boundary |

Reference precise, repository-available sections where possible. Do not make the agent
load an entire large specification when only a small portion is relevant, and never cite a
planning-time upload such as `project_context.zip` as an implementation dependency.

## Input contracts

Describe every structured input consumed by the implementation, including field semantics,
validation, identifiers, units, versioning, and allowed unknowns. Prefer references to
canonical schemas over duplicated definitions.

```json
{
  "example": "replace with a real contract or schema reference"
}
```

## Output contracts

Describe every structured output, its exact location or API boundary, ownership,
validation, error behavior, determinism expectations, and downstream consumers.

```json
{
  "example": "replace with a real contract or schema reference"
}
```

## Interfaces to implement or modify

```text
Replace with signatures, protocol definitions, CLI contracts, endpoints, or file formats.
Do not paste full implementations here.
```

Define responsibilities and stable boundaries precisely enough to prevent incompatible
agent interpretations.

## Behavioral requirements

1. TODO

Cover observable normal paths, ordering, validation, idempotency, retries, timeouts,
partial failures, and edge cases.

## Non-functional requirements

- TODO

Include only package-specific requirements for performance, security, auditability,
observability, portability, compatibility, or maintainability. Repository-wide rules remain
in `AGENTS.md`.

## Files expected to change

- `path/to/file`

This is a change-surface expectation, not permission for broad edits. Unexpected adjacent
changes must be justified in the completion report.

## Required tests

### Unit tests

- TODO

### Integration tests

- TODO

### Contract, schema, or build tests

- TODO

State concrete cases, fixtures, mocked boundaries, expected assertions, and any external
systems that tests must never call.

## Verification commands

```bash
replace-with-project-command
```

Every command must also appear verbatim in `manifest.yaml` and must exit successfully.

## Acceptance criteria

- [ ] TODO

Use binary, externally verifiable criteria rather than vague statements such as “clean
code”.

## Definition of Done

This work package is complete only when:

- all in-scope deliverables exist;
- all acceptance criteria are met;
- all required verification commands pass;
- required documentation reflects implemented behavior;
- no secrets or real credentials are committed;
- `.agent-state/reports/WP-NNN.json` exists and has status `completed`;
- no future work package has been implemented prematurely.

## Completion report

Write:

```text
.agent-state/reports/WP-NNN.json
```

Using this minimum contract:

```json
{
  "work_package": "WP-NNN",
  "status": "completed",
  "summary": "",
  "files_changed": [],
  "interfaces_added_or_changed": [],
  "verification": [
    {
      "command": "",
      "status": "passed",
      "details": ""
    }
  ],
  "architecture_decisions": [],
  "deviations": [],
  "remaining_issues": []
}
```

The report must be factual. It must not hide failed acceptance criteria, failed commands,
or unresolved blocking conflicts.
