# WP-001: Example package — replace before execution

## Metadata

```yaml
id: WP-001
title: Example package — replace before execution
status: planned
depends_on: []
```

## Objective

Demonstrate the required shape of a work package. This placeholder intentionally contains
no project implementation requirements and must never be executed unchanged.

## Business and workflow context

This package exists only to make the skeleton self-validating before project-specific work
packages are generated.

## Scope

- Confirm that the reusable skeleton is internally consistent.
- Produce no application feature code.

## Out of scope

- Any product or domain implementation.
- Refactoring existing project code or documentation.
- Provider integration or production configuration.

## Prerequisites

- The skeleton has been created from the GitHub template or applied with the overlay
  installer.
- `AGENTS.md` has been reviewed.

## Authoritative inputs

| Input | Location | Required sections | Purpose |
|---|---|---|---|
| Skeleton guide | `.tools/work-package-orchestrator/README.md` | Entire document | Explains setup |
| Agent rules | `AGENTS.md` | Entire document | Defines global constraints |

## Input contracts

None.

## Output contracts

A completion report would be required if this placeholder were converted into a real
package.

## Interfaces to implement or modify

None.

## Behavioral requirements

1. Do not implement application functionality.
2. Stop and report that this file must be replaced before real execution.

## Non-functional requirements

None beyond `AGENTS.md`.

## Files expected to change

None.

## Required tests

None.

## Verification commands

```bash
uv run --project .tools/work-package-orchestrator python .tools/work-package-orchestrator/run_work_packages.py --validate-only
```

## Acceptance criteria

- [ ] This example has been replaced by an actual project work package.

## Definition of Done

This example is never considered complete in its current form.

## Completion report

If converted into a real package, write:

```text
.agent-state/reports/WP-001.json
```

Do not create a completed report for this placeholder.
