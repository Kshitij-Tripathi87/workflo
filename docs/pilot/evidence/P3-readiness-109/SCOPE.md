# P3 executor readiness #109 — frozen diagnostic scope

- **Task:** [#109](https://github.com/Kshitij-Tripathi87/workflo/issues/109)
- **Immutable base:** `34164a9b355935bdac63a0873db9b91ff63f0187` (PR #108, `impl/p3-repro` exact head observed on 2026-12-03)
- **Isolated branch:** `diagnose/p3-executor-readiness-109`
- **Authorization:** owner's 2026-12-03 request to work through the open Workflo issues; issue #109 permits **test-first diagnosis only**, NOT production-runtime repair or release acceptance.
- **Write allowlist (fixed before tests/source edits):**
  - `packages/executor/tests/helpers.ts` — test-only child-process observation, no production runner changes
  - `packages/executor/tests/adversarial.test.ts` — preserve exact expected readiness, result and teardown assertions; on assertion failure emit only bounded classified diagnostics
  - `packages/executor/tests/process-lifecycle.test.ts` — new focused test-only process-event regression
  - `docs/pilot/evidence/P3-readiness-109/**` — scoped plan/report and reproducible observations
- **No-touch:** `packages/executor/src/**`, `packages/sandbox/src/**`, production APIs/auth/RLS/schema/runner/receipts, workflow/security configurations, test timeout and retry settings, existing evidence, other branches, `main`, `AGENTS.md`.
- **Known independent failures:** BL-02 under PostgreSQL FORCE RLS; scanner findings 17 redacted secret patterns and 21 dependency occurrences; compatible-mode cgroup issue; none may be suppressed or claimed resolved by this task.
- **Review boundary:** maintain distinct `CRASHED`, `READY_TIMEOUT`, `READY`, check result and teardown assertions. No retries, xfail, skips, longer deadlines or altered health semantics.
- **Reproduction:** CI #106 head `5804391...` [workspace job](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/46862646410) daemon expected READY but was CRASHED (14 pass/1 fail); local #107 fresh execution observed crash fixture READY_TIMEOUT vs CRASHED (14 pass/1 fail). CI [#108 latest head](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/47022972937) passed 15 executor tests without cache, suggesting intermittent behavior. These are distinct observations, not a proven common cause.
- **Hypothesis to test:** the current test `LocalTestRunner.wait()` registers an `exit` handler each time it is called; a later call after a process exit can wait forever, affecting teardown timing and obscuring startup failures. Keep this separate from any unproven daemon startup root cause.
- **Evidence rule:** classify exit code, signal, elapsed time and bounded error classes only. Never emit raw environment, stdout/stderr contents, remote fixture paths, credentials or source.
- **Stop rule:** if reproduction indicates a runtime/security bug, leave it red and require a separately reviewed production task. No merge or acceptance without owner authorization.
