# Day 3 report — CI reconciliation + 3 green security runs + outreach draft (2026-12-23)

Day 03 summary: root-caused the "flaky CI" premise (C5 resolved, no
owner decision needed), rebuilt the wiped harness and ran the security
integration suite **3× green (33 passed each)** on this real-kernel host
with zero tests quarantined, and drafted partner outreach (12 slots +
message) for the founder to send. No runtime code changed.

## Done (with evidence)

- **CI forensics (GitHub API + workflow files), STATUS §2A:**
  - linux-gate all-time 273 success / 240 cancelled / 58 failure; last
    failure before our Day-2 tests = **2026-12-04** (old branch); `main`
    12-15→12-22: zero failures.
  - The 6 "cancelled" runs in the audit window = `concurrency:
    cancel-in-progress: true` (five in a 25-min push cluster on 12-15,
    one on 12-22) — not flakiness. **C5 resolved.**
  - At `f17256f`: every workflow green except linux-gate; step
    forensics show the ONLY failure is "Agent-layer unit suites" (our
    Day-2 triage tests) and a cascade that **skips the real
    integration gate**; the golden-run step itself passed. Recorded as
    backlog **BL-C** (make the integration step `if: always()` — runs
    more tests; founder decision; not changed today).
- **Harness rebuilt after the environment reset** (all outside the
  repo): venv (fast suite 505 passed), bwrap 0.11.0 (first build linked
  a stale libcap 2.25 → `unknown cap: CAP_BPF`; relinked against system
  libcap 2.66), dnsmasq 2.92, runtime image, fixture `6402f6c6`,
  IPv4 shim.
- **3 consecutive green security-suite runs** (plan Day-3 acceptance):
  `33 passed` ×3 — 277.98 s / 277.75 s / 277.67 s
  (`pytest -p wf_ip_shim packages/sandbox-runtime/tests/integration`,
  root, real namespaces; logs `/tmp/audit/results/gate-{1,2,3}.log`,
  ephemeral). No test quarantined, skipped or loosened.
- **Outreach draft:** `docs/pilot/outreach-DAY03.md` — 12-slot invite
  list (sourcing channels), short message template honouring the claims
  policy (no "secure"/"tamper-proof", links the limitations page),
  follow-up rules.

## Not done / slipped (why)

- **Outreach not sent** — needs the founder's names and mail access
  (session has neither; never invent recipients). Draft is ready.
- **EC2 run of the suite** — owner-blocked (AWS credentials), folds
  into the standing Day-1 EC2 item.
- **BL-A (GAP-01/02/03 scheduling), BL-C (workflow step), alerts** —
  founder decisions pending; none block Day 4.

## New failures or risks found

- **CI's kernel gate is masked** while the triage tests are red
  (unit `-x` → integration step skipped). Local 3× green does not show
  on GitHub until Day-4/5 fixes land. Documented; not worked around.
- Harness lives outside the repo and dies on every environment reset —
  third rebuild today. Rebuild recipe now in STATUS §1/§2A.

## Decisions made (ADR refs)

- None new (C5 resolved as a factual reconciliation, STATUS §7).
- Pending founder: BL-A, BL-C.

## Acceptance criteria status

- [met] Root causes of flaky tests identified (C5: concurrency cancels
  + stale branch failures; current red = intentional triage tests).
- [met] 3 consecutive green security-suite runs (33×3, real kernel).
- [met] Security tests never quarantined (shim swaps table family only;
  nothing skipped/loosened; triage tests left red on purpose).
- [met] Outreach **drafted** (list + message).
- [not met] Outreach **sent to ≥10** — owner action.
- [not met] Suite on EC2 — owner action.

## Scope cuts proposed

None (Day-3 items complete except owner-blocked sending/EC2). Standing
cut order unchanged.

## Tomorrow's first task (Day 4)

Fix gap 3 (cgroup attach fails closed on the default path — F-5 vs
PRD SEC-005 conflict resolved via ADR amendment; test-first against
`test_injected_cgroup_attach_failure_aborts_default_run`) and gap 1
(Landlock attestation host-observed channel; flip
`test_landlock_status_files_aggregate_into_attestation` in the same PR).
Security Reviewer pass on both.

## Budget check

- AWS: $0 (no access; alerts still owner-pending).
- Model/API: $0.
- Local compute: 3 × ~4.6 min gate runs + builds; no processes left
  running (each gate run tears down after itself — post-teardown tests
  passed in all three runs).
