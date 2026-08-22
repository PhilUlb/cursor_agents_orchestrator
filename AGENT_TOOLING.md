# Shared Cursor/Codex Agent Tooling

This repository now distributes two composable components:

- `.tools/agent-harness/` — deterministic quality gate, bounded repair, and Git policy;
- `.tools/work-package-orchestrator/` — autonomous sequential work-package execution.

The work-package model, prompts, state, completion reports, and independent verification are
shared. Only the Cursor and Codex process/hook adapters differ.

Start here for an existing repository:

- [Complete installation guide](docs/guides/agent-harness-existing-repository.md)
- [Fresh repository bootstrap](docs/guides/agent-harness-existing-repository.md#fresh-repository-bootstrap)
- [Harness behavior and configuration](.tools/agent-harness/README.md)

Typical Python + Codex dry run:

```bash
python3 install_agent_tooling.py /path/to/target-repo \
  --platform codex \
  --components harness,orchestrator \
  --profile python \
  --repair-rounds 1 \
  --dry-run
```

Typical Python + Cursor dry run:

```bash
python3 install_agent_tooling.py /path/to/target-repo \
  --platform cursor \
  --components harness,orchestrator \
  --profile python \
  --repair-rounds 1 \
  --dry-run
```

The default of `1` means exactly one automatic repair follow-up after an initial failing
quality gate. Change it repo-globally at any time:

```bash
python3 .tools/agent-harness/harness.py configure --repair-rounds 1
```

Supported hosts are Linux, macOS, and WSL. Native Windows is intentionally unsupported.

## Platform selected for this distribution repository

For backward compatibility, this distribution repository itself materializes Cursor in
`.cursor/` and keeps `orchestrator.json` on the Cursor provider. Repositories installed
from it receive only the platform chosen with `--platform`. Developing this distribution
repository with Codex instead is a reviewed platform migration: replace the root Cursor
configuration with the Codex template and change the provider config; never retain both
platform roots simultaneously.
