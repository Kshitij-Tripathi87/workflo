# C1 command and exit-code evidence correction

Date: 1 December 2026. Base: `f598cd9bd1338bfb714f28ea12755f6b0af886a7`, branch `impl/p0-baseline`.

Status: evidence prepared for independent review and owner acceptance. This is not final C1 acceptance or permission to start production implementation.

## Task contract

Complete the missing command record required by execution runbook §5. The allowlist is `docs/pilot/evidence/P1-baseline/**`, the baseline report/disposition matrix and `docs/pilot/DECISIONS-AND-STATUS.md`. No production source, existing tests, workflows, canonical contracts, ADR statuses, original-checkout files or original `AGENTS.md` may change. Temporary deliberately failing diagnostic tests/configurations are permitted only for the replay and removed in `finally` blocks. No merge, deployment, release, KVM installation or P3/P5 fix is authorized.

Acceptance: record exact commands, working directories, versions and actual process exit codes; reproduce Vitest comparisons with/without global setup, the overall `pnpm check` result and real-PostgreSQL failures; preserve the original 37 artifacts; regenerate and verify complete manifest coverage; push the correction to the existing documentation PR #98, then inspect its applicable PR-triggered workflows. Owner acceptance remains a separate checkpoint.

## Evidence provenance and reproduction

`commands.log` is a **fresh replay**, not a reconstruction of unavailable historical exit codes. The original logs/XML and preservation records remain unchanged. Every recorded process result references a separately captured output file in `replay/`. Nonzero exits and setup failures are retained. `replay/python-packages*.log` identifies the Python dependency snapshots; this does not introduce a repository lockfile or claim frozen dependency resolution.

New text captures redact local path prefixes and normalize terminal presentation before hashing: ANSI control sequences are removed, display tabs are expanded, and trailing horizontal whitespace/blank lines are stripped. Test messages, commands, counts and process exit codes are retained. This normalization is reproducible with `VERIFY.py --normalize-logs --regenerate` and does not touch any of the 37 historical artifacts.

The worktree is `<repo>/.worktrees/impl-p0-baseline`; `<home>` redacts only the local home-directory prefix. Toolchains are the existing owner-approved installations under `<repo>/.worktrees/.toolchains/`. The Ubuntu WSL distribution is used explicitly; the default Kali distribution is not the baseline environment. Common PATH/CI overrides are recorded in `commands.log`. Ambient environment variables and credentials are never dumped.

From a fresh Ubuntu WSL environment, run `python3 docs/pilot/evidence/P1-baseline/REPLAY.py` from the clean branch worktree. It expects an unused `.toolchains/c1-replay/venv`, existing approved toolchains and workspace Node dependencies, a non-root Linux user and free local test ports. It restores Python dependencies, captures the suites and diagnostics, and stops its synthetic PostgreSQL cluster. Run `SUPPLEMENT.py` afterwards for dashboard checks, retained cross-builds, artifact digests and checkout-preservation checks. Python tooling remains excluded under `.toolchains/`; PostgreSQL data stays in native Linux temporary storage because DrvFS does not provide the required directory permissions. The database uses synthetic local test roles and no production credentials.

This execution's initial `/tmp` Python environment disappeared between WSL invocations. The record includes a bootstrap failure for missing `asyncpg` (exit 1), a subsequent dependency-install attempt after that environment disappeared (exit 2), and a DrvFS PostgreSQL permission failure (exit 1). Recovery used a retained test venv, explicitly installed `asyncpg`, and created/used/stopped the database within one invocation in native Linux temporary storage. `REPLAY.py --postgres-only` implements that recovery without rerunning completed suites or discarding their evidence.

The helpers collect individual command results, including deliberate failures; their orchestration exit is not an all-tests-pass verdict. Next.js regenerated `apps/dashboard/next-env.d.ts` and `tsconfig.json` during the build. Their diff is retained as `replay/dashboard-generated-diff.log`; `SUPPLEMENT.py --cleanup-only` restores those two initially clean files and records the final documentation-only worktree status. The initial whitespace check found trailing spaces in the disposition edit (exit 2); they were corrected before the final check. No generated dashboard change is included in the correction.

## Fresh observed results

| Check | Printed outcome | Actual process exit |
| --- | --- | --- |
| Schema export | 24 schemas current | 0 |
| Schema tests | 312 passed | 0 |
| Python CLI | 148 passed | 0 |
| Control plane without PostgreSQL URL | 185 passed, 1 skipped | 0 |
| Worker engine | 204 passed | 0 |
| Gateway smoke | 2 passed | 0 |
| Worker host | 143 passed, 3 skipped | 0 |
| Go race suite, vet, gofmt | Tests pass; vet/gofmt clean | 0 each |
| CGO-free Linux amd64, macOS arm64, Windows amd64 builds | Cross-builds succeed | 0 each |
| Dashboard lint / production build | Lint and static build succeed | 0 each |
| `TURBO_FORCE=true pnpm check` | Executor reports 1 failed / 14 passed; Turbo reports success | **0 — false green** |
| Deliberate Vitest failure, db/events/executor, original global setup | 1 failed in each diagnostic | **0 each — false green** |
| Same deliberate failure, db/events/executor, config without global setup | 1 failed in each diagnostic | **1 each** |
| Real PostgreSQL repository integration test | 1 failed: expected policy count 8, observed 9 | **1** |
| Diagnostic copy changing only policy count 8 → 9 | 1 failed: `Could not refresh instance` after API-key creation | **1** |
| Original SQL isolation probe and corrected second probe | Expected SQL errors retained; tenant visibility/update/delete observations in logs | 0 each (psql scripts continue after SQL errors) |

`replay/pg-state.log` confirms non-superuser/non-BYPASSRLS owner and runtime roles, owner-held tables, nine policies and FORCE RLS on seven protected tables. The PostgreSQL test/diagnostic failures reproduce BL-03 and BL-02. The absent-URL control-plane skip retains the BL-01 limitation. A psql exit 0 does not establish every SQL statement succeeded: the first historical probe deliberately continues after SQL errors and includes its known duplicate-hash fixture failure; the corrected second probe shows tenant-specific visibility, `UPDATE 0`, `DELETE 0`, and no-context zero rows.

## Limits and checkpoint

Evidence class: **MOCK_TESTED / LOCAL_INTEGRATION_TESTED only**. Worker skips do not prove KVM or nft enforcement. Cross-compilation is not platform installation acceptance. CI success cannot establish reliable Vitest failure propagation while CI-09 remains open. No security finding is fixed or independently approved by this correction, and there is no real-KVM acceptance evidence.

The original checkout's fresh `status_sha256` and `diff_sha256` exactly match the historical preservation record; its status count remains **1,225**. See `replay/original-checkout-check.txt` and `original-checkout-before.txt`. These are digest/count records only: the original source diff is not copied into evidence or model output. The original checkout, its local `AGENTS.md` and its worktree registrations were not changed.

The owner accepted the component dispositions and ordering in the conditional C1 review, with `apps/agent-cli` FREEZE and `packages/workflo-datahub` NO-TOUCH. Final baseline evidence acceptance is still pending. P3/P5 remain unauthorized; C2 decisions and separate Tier 3 approvals remain required.

## Manifest verification

Run `python3 docs/pilot/evidence/P1-baseline/VERIFY.py --regenerate`, then run it without arguments. From this evidence directory also run `sha256sum -c SHA256SUMS`. After committing, run `VERIFY.py --committed` to hash the actual committed bytes and check that every manifest artifact is tracked. `SHA256SUMS` covers every evidence file except itself, including this report, command record, replay helpers and outputs. The verifier also checks all 37 historical artifact digests against the manifest at `f598cd9`.

Applicable GitHub Actions results for the pushed correction are inspected and recorded in the PR description, allowing the report/manifest to remain immutable while CI runs against the exact correction commit. PR #98 remains open and unmerged; final acceptance belongs to the owner and independent reviewer.
