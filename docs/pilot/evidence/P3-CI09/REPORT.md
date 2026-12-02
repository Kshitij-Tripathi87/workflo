# P3-CI09 — preserve Vitest failure propagation

Task: [#99](https://github.com/Kshitij-Tripathi87/workflo/issues/99).
Base: `221d7131fd0a5917b70a6dceb1130debc32703cd`; branch `impl/p3-ci09`.
Owner authorization: PILOT-012, 2 December 2026. Single implementation writer:
Codex CLI agent. Evidence class: **LOCAL_INTEGRATION_TESTED**, not production
security, runner enforcement, real KVM, M1 or release acceptance.

## Scope and implementation

Allowed changes are the three database global setups, the shared test-only
lifecycle/regression harness, two shared-helper cache inputs in `turbo.json`,
one regression step in the existing CI workspace job, task evidence and scoped
governance/status documents. The two scope amendments were recorded on #99
before editing configuration. No package versions/lockfiles or runtime/API/auth/
RLS/migration source changed. The original checkout and AGENTS.md are untouched;
the accepted P1 packet remains immutable.

The installed `embedded-postgres` 18.4.0-beta.17 imports `async-exit-hook` 2.0.1.
Its `beforeExit` handler uses a fixed zero code and overwrites Vitest's failure
status. The new setup imports no embedded database library into the test runner:
a plain Node child owns database startup and cleanup, while Vitest retains its
own exit status. Existing database names, ports and migrations are preserved.
Setup/migration errors clean up before propagating. IPC carries child startup/
cleanup errors, so even an upstream-masked child exit cannot hide them.

The helper has bounded startup/cleanup waits and a fallback limited to its own
child process group. The pinned library can retain an already exited process
after failed startup; the child clears that dead reference before cleanup.
This is test infrastructure, not a production process-isolation design.
Dependency upgrades must rerun the lifecycle matrix.

The shared helpers are explicit Turbo global dependencies, preserving cache
invalidation for all importing checks. The existing CI job now invokes the
regression harness after frozen installation; all previous gates remain intact.

## Commands, provenance and results

Ubuntu WSL; Node and pnpm versions are captured in `results/node.log` and
`results/pnpm.log`; dependency installation uses the existing frozen lockfile.
Installed Vitest is 2.1.9. `commands.log` records commands, cwd, selected
environment overrides and actual OS process exits. Local path prefixes are
redacted. Before hashing, only new terminal captures are normalized: ANSI escapes
removed, display tabs expanded, trailing horizontal whitespace/blank lines
removed. No historical P1 output is normalized or edited.

| Observation | Result | Actual exit |
| --- | --- | --- |
| Original setup: deliberate db/events/executor failure | 1 failed in each | **0 each**, defect reproduced |
| Original setup: root `pnpm check` with deliberate db failure | Failed assertion printed | **0**, defect reproduced |
| Repaired setup: same three direct failures | 1 failed in each | **1 each** |
| Repaired setup: root check with deliberate db failure | Reaches named failing test | **1** |
| Initial real-process lifecycle matrix | 12 expected-exit/cleanup cases passed | 0 |
| Expanded matrix with real cleanup-permission errors | **15 expected-exit/cleanup cases passed** | 0 |
| Full db suite | 27 passed | 0 |
| Full events suite | 26 passed | 0 |
| Full executor suite | 15 passed | 0 |
| Root lint/typecheck/test check, no injected failure | Passed | 0 |
| Helper-only cache probe | Task hash changes; restoring bytes restores hash | 0 for each dry run |

The expanded matrix runs five cases per package: deliberate assertion failure,
success, failure after setup, invalid server startup and cleanup-permission
failure after a passing assertion. Expected failures are asserted by the outer
plain-Node harness; they are not skipped/xfail'd or hidden with continue-on-error.
The harness checks printed test outcomes as well as exits, temporary cluster
directories, matching PostgreSQL processes and closed ports. Final zero-resource
audit output is captured separately after all suites finish.

Final cleanup audit: **exit 0**; no matching test cluster directories or servers,
and ports 55632/55633/55634 confirmed closed. Original-checkout preservation:
**exit 0**; status count remains **1,225**, and both status/track-diff hashes
exactly match the P1 preservation record. Only hashes/counts are captured, never
the original source diff. The Go provenance and compatible-mode cgroup issues
are not repaired or promoted to successful assurance by this task.

## Reproduction and artifact verification

From a fresh Ubuntu Linux non-root task checkout with frozen dependencies:

```text
node tests/verification/ci-09/regression.mjs
pnpm check
```

The first command must return 0 only after all expected exit/cleanup cases pass.
The second must return 0 without injected failures. `RUN.py` preserves original
captures by refusing to overwrite an existing named output. It documents exact
fixture contents and root-check injection for separate fresh evidence runs.
The red capture predates the setup migration and is tied to the immutable base;
`REWRITE.py` records the bounded migration and refuses to rewrite an already
changed setup. No reset of an existing checkout is part of reproduction.

`CHECK.py seal` normalizes new logs, creates source identities for the eight
implementation/configuration files and seals every artifact except SHA256SUMS
itself. `CHECK.py` verifies complete coverage, sources and the accepted P1 hashes;
`CHECK.py --committed` additionally checks actual committed Git bytes. The
credential-pattern scan is bounded and is not a comprehensive security review.
Inspect CI at the exact published head before accepting this task.

## Remaining gates

CI-09 is a foundation repair, not completion of P3. P3.5 must expose real
PostgreSQL failure. BL-02 remains P5.7, blocked by C2 ratification and specific
written C3 owner approval followed by independent review. No production repair,
donor integration or merge is authorized by this task. Go provenance and the
compatible-mode cgroup follow-up remain unresolved. No production assurance is
inferred from these passing test-harness checks.
