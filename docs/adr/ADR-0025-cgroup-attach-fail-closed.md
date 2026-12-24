# ADR-0025: Cgroup attach failure fails closed in every security mode

| Field | Value |
|---|---|
| Status | Accepted (plan Day 4, 2026-12-26 execution date; work done 2026-12-23) |
| Supersedes | F-5 "compatible mode records and continues" (`register_process` docstring, spec §5.3) |
| Driven by | PRD SEC-005 (P0, never-cut) + 21-day plan Day-4 acceptance criterion |

## Context

`register_process` attaches each spawned workload to the sandbox cgroup
after `Popen`. The pre-existing F-5 design had two modes: hardened
raised on attach failure; compatible recorded `CGROUP_ATTACH_FAILED`
and continued the run, with the receipt reporting
`cgroup_attached=false`.

PRD SEC-005 requires: *"Injected attach failure aborts before code
runs"* — with no mode qualifier. SEC-* is on the never-cut list, and
the plan's Day-4 acceptance repeats it ("the run aborts, no code
executes, and the receipt shows the failure stage and a stable exit
code"). The pilot default (`workflo run`) uses compatible mode, so
F-5 left the pilot's primary path non-fail-closed.

A related defect (GAP-10): `register_process("test")` runs after the
workload has already exited, so the kernel answers ESRCH; compatible
mode recorded that expected race as an attach failure and every healthy
receipt claimed `cgroup_attached=false`.

## Decision

1. **Genuine attach failures (any `OSError` other than ESRCH) raise in
   BOTH modes.** The event is still written to the ledger first
   (`CGROUP_ATTACH_FAILED`), then the run aborts; `run()` maps it to
   `run_status=failed`, `failure_stage=<current stage>`, runs emergency
   teardown, and still produces a receipt. CLI exit code follows the
   existing stable table (execution failure).
2. **ESRCH is benign, precisely scoped.** If the attach fails with
   `errno == ESRCH`, the PID is already gone; membership was
   established before exec by the pre-exec cgroup join
   (`bwrap.run_bwrap`: `echo $$ > cgroup.procs && exec ...`). No
   failure is recorded (GAP-10 fix).
3. The `no cgroup at all` branch is unchanged: recorded as
   `CGROUP_NOT_ATTACHED`, hardened mode still refuses (out of Day-4
   scope; real runs always create the cgroup or fail at stage 6).

## Consequences

- Receipts on healthy runs report `cgroup_attached=true` with an empty
  `cgroup_attach_failures` (ESRCH no longer pollutes them).
- An injected/hardware attach failure aborts at the registering stage
  (probe = `probes`, app = `app`, …) — before tests/app/agent code.
- Compatible mode loses "best-effort attach"; anything that needs the
  old behavior must state so in a new ADR.
- Tests updated in the same change:
  `test_cgroup_attach_failure_aborts_compatible` (was
  `..._never_silent_compatible`), `test_cgroup_attach_esrch_on_reaped_workload_is_benign`,
  and the Day-2 triage pair (SEC-005, GAP-10).

## Alternatives considered

- Keep F-5 compatible-continue and weaken SEC-005 — rejected: never-cut
  list, and the plan is the founder's source of truth for acceptance.
- Fail closed only when the pre-exec join is also missing — rejected:
  unobservable at register time; ESRCH already distinguishes the
  expected case cleanly.
- Move attach before spawn only, drop post-hoc attach entirely —
  rejected for Day 4 (larger blast radius; the join remains the primary
  path either way). Candidate follow-up in `docs/backlog.md`.
