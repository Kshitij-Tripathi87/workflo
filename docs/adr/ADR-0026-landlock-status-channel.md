# ADR-0026: Landlock attestation status moves to a workload-unwritable channel

| Field | Value |
|---|---|
| Status | Accepted (plan Day 4, work done 2026-12-23) |
| Fixes | GAP-09 (audit): workload-forged `landlock-status-*.json` flowed into the signed receipt |
| Driven by | PRD SEC-003/EV-004 ("receipt records actual enforcement, not config intent"), CONTEXT §3/§9 |

## Context

The in-sandbox wrapper (`landlock_exec.py`) writes a status JSON that
the supervisor aggregates into the receipt's
`security_attestation.landlock`. The file was written to
`/workflo/artifacts/landlock-status-<workload>.json` — and the
artifacts directory is bind-mounted **read-write** into the sandbox and
is in every workload's Landlock write allow-list (the workload must
write `pytest-report.json` there).

Audit repro GAP-09: a hostile workload overwrote the file; the signed
receipt then carried `reason: "FORGED_BY_WORKLOAD"`. The opposite
forgery (claiming `LANDLOCK_APPLIED` when no ruleset was ever applied)
was accepted with no cross-check at all. The attestation input was
workload-controlled.

## Decision

1. **Dedicated status channel:** the wrapper writes to
   `/workflo/landlock-status/landlock-status-<workload>.json`, bound
   from a run-root directory (`landlock_status_dir`, sibling of
   `landlock-rules.json`). The path is **not** in any workload's
   Landlock write allow-list — the root rule grants read only — so
   after `LANDLOCK_RESTRICT_SELF` the workload cannot create, open for
   write, or truncate it.
2. **Pre-opened FD:** `landlock_exec` opens the status file with
   `O_WRONLY|O_CREAT|O_TRUNC|O_CLOEXEC` **before** applying the
   ruleset and writes through that FD afterwards. Landlock checks path
   access at open time, so the pre-opened FD stays writable while every
   later workload `open()` is denied. `O_CLOEXEC` closes the FD at
   exec — the workload never inherits it.
3. **Host reads only the new channel:** `_landlock_outcome` globs the
   run-root status dir. Files appearing under `artifacts/` are
   ignored. No status ⇒ `applied=false, reason="no_status_reported"`
   (fail closed).
4. Open-status failure is non-fatal (status is observability, not
   enforcement): the host simply sees no status and the attestation
   fails closed — never silently "applied".

## Consequences

- A workload-writable file can no longer influence the receipt's
  Landlock attestation in either direction (GAP-09 triage test
  `test_landlock_attestation_fails_closed_on_workload_status_only`
  goes green; it still fails if anyone reintroduces the artifacts
  glob).
- `dev_check` and the dev-CLI fixture read/write the new path.
- Three existing tests updated in the same change (fixture paths only,
  assertions unchanged): landlock aggregate ×2, status-path-per-workload.
- Requires the Landlock wrapper — runs without Landlock
  (`landlock_requested=false`) are unaffected (`not_requested`).

## Alternatives considered

- HMAC/sign the status with a per-run secret — rejected: the secret
  would be visible inside the sandbox (env or RO-bound file), so the
  workload could forge the MAC too.
- Host samples the file immediately after spawn — rejected: racy
  (wrapper write vs. workload start) and still workload-writable.
- Drop in-sandbox status entirely; host can't observe Landlock state of
  a dead process — rejected: no host-side query API exists for another
  process's Landlock domain; the wrapper is the only observer.
