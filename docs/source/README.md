# Project Source Map

> Planning template. Replace this file with a project-specific source map before running
> implementation work packages.

## Purpose

Record the authoritative project inputs that constrain implementation: specifications,
existing repository behavior, decision records, schemas, contracts, migration findings,
and other supplied context. State which source governs each concern and how conflicts are
resolved.

`project_context.zip` is an input to the planning step only. Cursor implementation agents
will not automatically receive that archive. Any requirement they need must therefore be
captured in repository-owned architecture documents, contracts, or the relevant work
package rather than referenced only by an upload filename.

## Authority and precedence

Replace this section with the project's actual precedence rules. Distinguish at least:

1. explicit approved decisions;
2. normative specifications and contracts;
3. tested current behavior that must be preserved;
4. implementation guidance or non-binding background material;
5. unresolved or contradictory evidence.

Do not present conflicting sources as simultaneous requirements. Record the selected source
of truth or mark the conflict as unresolved.

## Authoritative source register

| Priority | Source | Repository location or origin | Governs | Status and notes |
|---:|---|---|---|---|
| 1 | TODO | `path/to/source` | TODO | TODO |

Use repository-relative paths whenever the source exists in the repository. For material
supplied only during planning, distill all implementation-relevant requirements into the
stable repository documents and work packages.

## Project-wide constraints extracted from the sources

- TODO

Keep this section concise. Stable technical structure belongs in `docs/architecture/`;
package-specific detail belongs in the relevant file under `docs/work-packages/`.

## Conflicts, assumptions, and unresolved questions

- TODO

Record only material issues. A non-blocking assumption must be explicit and conservative.
A blocking conflict must not be silently resolved by an implementation agent.

## Referencing rules for work packages

- Reference precise repository files and headings rather than telling every agent to read all
  available context.
- Do not cite `project_context.zip` as an implementation-time dependency.
- Repeat a requirement inside a work package only when the package must be independently
  executable and the canonical source is not otherwise available to the agent.
- Keep source precedence consistent with `AGENTS.md` and `docs/architecture/*.md`.
