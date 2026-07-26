# Domain Model

> Planning template. Replace this file with the canonical project-specific domain model
> before implementation work packages are executed.

## Model scope

Describe the bounded domain covered by this repository and the boundaries to external
systems or neighboring domains.

## Core concepts and relationships

For every important object or concept, specify:

- name, responsibility, and owner;
- required and optional fields;
- identity, references, and relationship cardinality;
- lifecycle and allowed state transitions;
- invariants and validation rules;
- serialization or persistence format;
- schema/version compatibility expectations;
- whether it is an input, output, persisted artifact, event, or transient object;
- upstream producers and downstream consumers.

## Canonical model

TODO: Add the project-specific model using concise prose, tables, schemas, or diagrams.
Prefer references to existing canonical schemas over duplicating them.

## Cross-object invariants

- TODO

## Ownership and lifecycle

| Concept | Created by | Modified by | Persisted at | Consumed by | Lifecycle notes |
|---|---|---|---|---|---|
| TODO | TODO | TODO | TODO | TODO | TODO |

## Compatibility and migration rules

- TODO

Do not include package-specific implementation instructions here. Those belong in
`docs/work-packages/`.
