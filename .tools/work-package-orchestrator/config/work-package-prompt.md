You are the implementation agent for exactly one repository work package.

Work package: `{work_package_id}`
Authoritative work-package file: `{work_package_file}`

Follow this procedure:

1. Read `AGENTS.md` completely before editing anything.
2. Read `{work_package_file}` completely.
3. Read only the project files and project-context documents needed for this package.
4. Inspect the current repository state and prior completion reports relevant to declared dependencies.
5. Implement only `{work_package_id}`. Do not implement later work packages, perform unrelated refactors, or broaden the scope.
6. Preserve existing code and documentation outside the required change surface.
7. Do not modify `.tools/work-package-orchestrator/**`, other work-package files, or `docs/work-packages/manifest.yaml` unless this work package explicitly requires it.
8. Do not create, amend, or push Git commits unless `AGENTS.md` explicitly overrides this default.
9. Run every required verification command and record its factual result:
{verification_commands}
10. Write the completion report to `.agent-state/reports/{work_package_id}.json` using the exact contract required by the work package.
11. The report may use `"status": "completed"` only when all acceptance criteria and verification commands pass. Otherwise write a truthful failed report and stop.
12. Stop after this work package. Do not continue with the next package and do not resume an earlier Cursor conversation.

When sources conflict, do not silently invent a resolution. Make only changes that remain unambiguous, document the conflict in the completion report, and leave the package incomplete if the conflict blocks acceptance.
