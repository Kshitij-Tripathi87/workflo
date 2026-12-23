# Day 2 report — Phase-6 gap triage (executed 2026-12-22; plan date 2026-12-24)

Day 02 summary: re-read the four Phase-6 gap areas in source, produced the
final list of open gaps, and landed one+ failing test per open gap —
7 tests, all red for the right reason. No runtime code and no existing
tests were changed.

## Done (with evidence)

- **Triage complete** (STATUS.md §4, "Day-2 Phase-6 triage"): gaps 1, 3, 4
  partially fixed; gap 2 open; 6 distinct open sub-gaps identified with
  file/line evidence (GAP-05, GAP-06, GAP-09, GAP-10, missing nft
  read-back, F-5-vs-SEC-005 conflict).
- **7 failing tests landed** in
  `packages/sandbox-runtime/tests/test_phase6_gap_triage.py`:
  - Gap 1: `test_landlock_attestation_fails_closed_on_workload_status_only`
    — fails: `GAP-09: receipt claimed LANDLOCK_APPLIED ... (got applied=True, reason=None)`
  - Gap 2: `test_nftables_rules_read_back_after_apply` (DID NOT RAISE),
    `test_network_addresses_scoped_per_run` (shared 10.200.0.1),
    `test_kill_stale_dnsmasq_spares_other_run` (killed pid 4242)
  - Gap 3: `test_injected_cgroup_attach_failure_aborts_default_run`
    (run continued, success=True), `test_receipt_ignores_esrch_on_reaped_workloads`
    (failures `['probe', 'test']`)
  - Gap 4: `test_timeout_kills_whole_process_tree` (outcome='hung' after
    the 12 s external watchdog)
- **Suite impact:** runtime unit suite `7 failed, 319 passed, 1 skipped` —
  only the new file is red; existing tests untouched (no quarantine, no
  loosening). File runs in ~12 s.
- **Day-1 deliverables merged earlier today:** PR #153 → `main` at `29c6701`.
- **Docs:** STATUS.md §4/§8/§9 updated; `docs/backlog.md` created
  (GAP-01/02/03 scheduling proposal BL-A, fix-PR companion notes BL-B);
  this log.

## Not done / slipped (why)

- **No fixes** — Days 4-5 own them (test-first: these tests are the red
  state that goes green with the fixes).
- **Real-kernel verification of the new tests:** not applicable yet —
  they are unit/contract tests; the adversarial/integration gate runs on
  Days 5-7 (and needs the rebuilt harness / EC2 per STATUS §1).
- **Day-3 items** (CI de-flake premise, outreach) not started — next.
- **EC2 + budget alerts** still owner-blocked (Day-1 leftovers).

## New failures or risks found

- GAP-05's mechanism is worse than "hangs": the no-timeout
  `communicate()` runs on the orchestrator thread, **freezing the event
  loop**, so no in-loop watchdog can ever fire (this shaped the test
  design: watchdog outside the loop).
- The F-5 compatible-mode design directly conflicts with PRD SEC-005
  (never-cut) on the pilot's default path — recorded, resolution needed
  in the Day-4 fix PR (ADR amendment).
- One pre-existing test enshrines GAP-09's behavior
  (`test_landlock_status_files_aggregate_into_attestation`) — flagged as
  a mandatory companion change, not touched today.

## Decisions made (ADR refs)

- None new. Existing: C1-C4 recorded (STATUS §7). SEC-005-vs-F-5 conflict
  flagged for Day 4 (no ADR written today — Day 1's "no runtime code
  changes" spirit; Day 4 owns the amendment).

## Acceptance criteria status

- [met] Each open gap has a test that fails while the gap exists (7 tests,
  exact failure messages in STATUS §4).
- [met] Final list of open gaps recorded (STATUS §4 triage table).
- [met] No runtime code changed; existing suite untouched (319 passed).
- [met] Extras logged to docs/backlog.md instead of done.
- [not started] Day-3 criteria (CI, outreach) — due next.

## Scope cuts proposed

None today (audit/triage days are on plan). Standing cut order unchanged:
Inspector polish → GitHub Action → Express profile → dashboard agent
views. Never-cut list untouched.

## Tomorrow's first task (Day 3)

Reconcile the CI premise (C5: `main` is green — verify on the branch,
root-cause any branch-level flake, never quarantine), then partner
outreach (10+ candidates), then start Day-4 fixes against the red tests
if time allows. Before any real-kernel gate run: rebuild the harness
(STATUS §1).

## Budget check

- AWS: $0 this session (no AWS access); owner still owes EC2 + alerts.
- Model/API: $0 (no model calls; gateway unconfigured).
- Wall clock: triage + test authoring ≈ one focused session; file runs in
  12 s, no long-running processes left (timeout test reaps its fixtures).
