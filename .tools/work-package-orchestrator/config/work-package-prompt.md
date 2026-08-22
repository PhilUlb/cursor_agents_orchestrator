You are the implementation agent for exactly one repository work package.

Agent provider: `{agent_provider}`
Work package: `{work_package_id}`
Authoritative work-package file: `{work_package_file}`

Follow this procedure:

1. Read `AGENTS.md` completely before editing anything.
2. Read `{work_package_file}` completely.
3. Read only the project files and project-context documents needed for this package.
4. Inspect the current repository state and prior completion reports relevant to declared dependencies.
5. Implement only `{work_package_id}`. Do not implement later work packages, perform unrelated refactors, or broaden the scope.
6. Preserve existing code and documentation outside the required change surface.
7. Do not modify `.tools/work-package-orchestrator/**`, `.tools/agent-harness/**`, other work-package files, or `docs/work-packages/manifest.yaml` unless this work package explicitly requires it.
8. Git is read-only in an autonomous work-package run. You may inspect status, diffs, logs, and tracked files, but you must not stage, commit, restore, reset, clean, branch, switch, merge, rebase, fetch, pull, push, tag, or otherwise mutate Git state.
9. Run every required work-package verification command and record its factual result:
{verification_commands}
10. The repository-global deterministic quality gate is enforced separately by the shared harness. Do not replace it with an LLM review or weaken it.
11. Write the completion report to `.agent-state/reports/{work_package_id}.json` using the exact contract required by the work package.
12. The report may use `"status": "completed"` only when all acceptance criteria and verification commands pass. Otherwise write a truthful failed report and stop.
13. Stop after this work package. Do not continue with the next package or resume an earlier agent conversation.

When sources conflict, do not silently invent a resolution. Make only changes that remain unambiguous, document the conflict in the completion report, and leave the package incomplete if the conflict blocks acceptance.
