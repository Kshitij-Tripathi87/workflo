# Backlog

Extras noticed while working, logged per CONTEXT §8.4 (anti-drift): not in
today's task list, not done. Nothing here may displace a day-plan item
without the founder's call.

## Scheduling decisions needed (from the Day-1/2 audits)

- **BL-A — GAP-01/02/03 are not Phase-6 gaps but are Gate-1 blockers.**
  Audit criticals on never-cut paths: GAP-01 (dependency install executes
  repo code on the host as root), GAP-02 (workload forges test counts in
  the signed receipt), GAP-03 (five ways to SUCCESS/exit 0 with nothing
  tested). The plan allocates Days 4-5 to the four Phase-6 gaps only.
  Options for the founder:
  1. Fold GAP-01 and GAP-03 into Days 4-5 alongside Phase-6 work (both
     are fail-closed changes with clear acceptance), keep GAP-02 for Day 6
     alongside the adversarial suite (its fixture is already built);
  2. Keep the plan as written and spend the Gate-1 contingency (Days 8-9
     become fix days, website + Action cut) on them;
  3. Rebalance explicitly.
  Recommendation: option 1 — Gate 1 (end of Day 7) fails on these three
  if unfixed, and the never-cut list says escalate rather than cut.

- **BL-B — companion changes for the Day-4/5 fix PRs** (see STATUS §4
  triage): update `test_landlock_status_files_aggregate_into_attestation`
  with the Gap-1 fix; ADR amendment for F-5 compatible-mode vs PRD
  SEC-005 (plan/PRD win for the pilot). Both need a Security Reviewer
  pass (AGENTS.md §11 / CONTEXT §8.5).

## Small findings (logged, not scheduled)

- **BL-01** — `run-dev` (v5) is the strictest path (sealed tests,
  hardened mode); `workflo run` has no hardened flag (GAP-07 note).
  Candidate Day-4/5 decision: expose `--security-mode hardened` or make
  the pilot default hardened once SEC-005 fails closed.
- **BL-02 / SEC-01** (from the 1-Dec audit, fix status Unknown here):
  API-key creation under forced RLS; refresh-token scan allows DoS.
  Not re-verified in this audit — verify before the Day-11 auth work.
- **BL-03** — PRD/CONTEXT say receipt "v3"; code emits v4/v5 (decision
  C4: v4 is the pilot target). Docs correction pass when the five spec
  docs get their first maintenance edit.
- **BL-04** — `docs/security/security-hardening-spec.md` (494 lines,
  cited by CONTEXT §6) is absent from the tree; locate or re-derive
  before claiming Phase-6 spec coverage.
- **BL-05** — audit host lacks `CONFIG_NF_TABLES_INET` → the real-kernel
  gate needs the IPv4 shim here (or run on EC2/CI); IPv6 filtering is
  still unexercised anywhere (Day-6 adversarial suite should add an IPv6
  egress case on a capable host).

## Reading queue (source-only until read)

- control-plane auth/dispatch internals; `apps/dashboard`;
  `packages/npm-workflo`; `action.yml`; `docs/pilot/SHARED-QA-WORK-ORDER.md`;
  PR #139 plan docs; master-context §18 middle.
