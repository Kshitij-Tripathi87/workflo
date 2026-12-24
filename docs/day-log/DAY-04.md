# Day 4 — 2026-12-23 (plan date 12-26, running 3 days ahead)

**Plan task:** "Day 4 — GAP-06, GAP-05 fixes. cgroup attach fails closed (resolve F-5 vs SEC-005 with an ADR amendment) and Landlock attestation gains a host-observed channel (flip the enshrining test in the same PR, Security Reviewer pass)."

**Acceptance (plan):** cgroup attach failure fails closed; Landlock ABI mismatch handled explicitly; with the failure injected the run aborts, no code executes, and the receipt shows the failure stage and a stable exit code.

## Done with evidence

1. **SEC-005 / F-5 resolved — ADR-0025.** `register_process` now raises `RuntimeError` on genuine attach failure in **both** security modes (after recording `CGROUP_ATTACH_FAILED`); `run()` maps it to `run_status=failed`, `failure_stage=<current stage>`, emergency teardown, and still builds the receipt. Supersedes the F-5 "compatible records and continues" behavior.
   - Tests: `test_injected_cgroup_attach_failure_aborts_default_run` (triage) green; companion `test_cgroup_attach_failure_aborts_compatible` (was `..._never_silent_compatible`) updated to expect the abort; `test_cgroup_attach_failure_hardened_fails_closed` unchanged and green.
   - Receipt failure path verified in source: `run()` except handler → `_emergency_teardown()` → failed status + stage → `_build_receipt()` carries `run_status`/`failure_stage`.
2. **GAP-10 fixed (same ADR).** Attach failure with `errno == ESRCH` (already-reaped PID; membership came from the pre-exec join in `bwrap.run_bwrap`) returns benignly — healthy receipts no longer record `CGROUP_ATTACH_FAILED`. New test `test_cgroup_attach_esrch_on_reaped_workload_is_benign`; triage `test_receipt_ignores_esrch_on_reaped_workloads` green.
3. **GAP-09 fixed — ADR-0026.** Landlock status moved out of the workload-writable artifacts dir:
   - `bwrap.py`: `--status /workflo/landlock-status/...` + `--bind` from run-root `landlock_status_dir()` (same placement pattern as `landlock-rules.json`), dir created in `run_bwrap` before spawn.
   - `landlock_exec.py`: `open_status()` opens `O_WRONLY|O_CREAT|O_TRUNC|O_CLOEXEC` **before** the ruleset is applied; `write_status(fd, …)` writes through that FD on every exit path (Landlock checks access at open time; the FD closes at exec, so the workload never inherits it).
   - `supervisor._landlock_outcome`: reads only the run-root status dir; files under `artifacts/` ignored; no status → `applied=false, reason="no_status_reported"`.
   - `build_runtime_image.sh`: image now contains `workflo/landlock-status` (bind dest must pre-exist under the ro root — first gate attempt after the move failed 20 with `bwrap: Can't mkdir /workflo/landlock-status: Read-only file system`).
   - Test: triage `test_landlock_attestation_fails_closed_on_workload_status_only` green.
4. **Landlock ABI policy recorded — ADR-0027** (mask to running kernel; hardened refuses ABI 0 pre-spawn; compatible records the downgrade; never silent). No code change; DESIGN §14 ADR-008 now has its concrete text.
5. **Companion/enbscribing tests updated in the same change (none skipped, none loosened):** `test_landlock.py` status path; `test_supervisor_receipt.py` compatible-attach expectation + 2 landlock fixtures; `test_landlock_gate.py` 2 status helpers (+ new assertion that the old artifacts path stays dead); `apps/workflo-cli/tests/test_local_dev_cli.py` fixture path; `dev_check.py` read path.
6. **Evidence:**
   - Triage: **3 passed, 4 failed** (Gap-1 + Gap-3 green; Gap-2 ×3 + Gap-4 ×1 red = Day-5 by design).
   - Runtime unit: **320 passed, 1 skipped**. CLI + schema: **505 passed**.
   - Real-kernel gate (root, IPv4 shim): **33 passed in 278.79 s** (`/tmp/audit/results/gate-day4.log`) — after the image fix above.
7. **Harness rebuilt after the environment reset:** venv (13 editable projects), bwrap 0.11.0 (meson-less direct build, system libcap 2.66), dnsmasq 2.92, runtime image, fixture `6402f6c6`, IPv4 shim.
8. Docs: ADR-0025/0026/0027 + README rows; STATUS §3 rows, §4 Day-4 resolution, §8 Day-4 checklist, §9.

## Slipped / not done today

- **GAP-06 (nftables scope/read-back) and GAP-05 (timeout kill)** — the remaining 4 triage reds — are **Day-5 work per the triage split** (their tests exist and stay red; nothing skipped).
- **Security Reviewer pass** on ADR-0025/0026 + `register_process` + wrapper FD flow — required by AGENTS.md before merge; flagged on the PR, **not yet performed** (founder/reviewer action).
- Adversarial suite rerun (Day-3 baseline: 27 passed) — not in Day-4 acceptance; rerun when network/cgroup surfaces change next (Day-5 GAP-06).

## New risks

- GAP-09's fix assumes the workload cannot open `/workflo/landlock-status` — enforced by the Landlock root rule (read-only). If a future rule table adds that path as rw, the channel is forgeable again; the triage test guards this.
- `build_runtime_image.sh` now owns the bind dest — a stale image (built before this change) breaks every Landlocked run with the mkdir error. Doctor does not check for it yet (candidate backlog line).
- Environment resets keep eating the harness (second reset in two days); rebuild commands live in STATUS §1/§2A only.

## Decisions taken (no founder input needed; all recorded in ADRs)

- SEC-005 applies to compatible mode too (plan/PRD over F-5) — ADR-0025.
- Status channel = pre-opened FD + host-side dir outside the write allow-list — ADR-0026 (alternatives: HMAC with in-sandbox secret, host sampling — rejected).
- ABI policy = existing behavior, recorded — ADR-0027.

## Acceptance status

- [x] Cgroup attach failure fails closed (both modes) — ADR-0025, tests green.
- [x] With the failure injected, the run aborts, no code executes, receipt shows failure stage + stable exit path — verified in source + unit tests.
- [x] Landlock ABI mismatch handled explicitly — ADR-0027.
- [x] Fast suites + real-kernel gate green (33/33).
- [ ] Security Reviewer pass before merge — open.

## Proposed cuts

None. Day-4 scope held; Day-5 plan (GAP-06, GAP-05) unchanged.

## Tomorrow's first task (Day 5)

GAP-06 + GAP-05 fixes against the 4 remaining reds: nftables read-back after apply (SEC-004), per-run address scoping, `kill_stale_dnsmasq` containment, and timeout kills the whole process tree without freezing the loop.

## AWS / API spend

$0.00 — no AWS resources, no model API calls (all tests local).
