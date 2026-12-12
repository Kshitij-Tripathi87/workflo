# WF-003 | Qualification record

**Decision held at NO-GO.** Record signed artifacts in approved restricted storage. Publish only sanitized references and SHA-256 digests here. Never include keys, tokens, cookies, connection strings, raw login payloads, customer data or private host details.

| Gate | State | Missing evidence |
|---|---|---|
| 1 · Security | BLOCKED | Approved independent reviewer, participation confirmation, signed combined review and retests |
| 2 · Infrastructure | BLOCKED | Authorized administrator, participation confirmation, topology approval and real network results |
| 3 · Operations | NOT_RUN | Agreed targets, timed restore, managed key recovery, alert acknowledgement and rollback |
| 4 · Execution | BLOCKED | Host and administrator authorization, guest traces and independent teardown |
| 5 · Receipts | BLOCKED | Gate 4, signing custody and independent offline verification |

## Records to complete

Copy a row for each approval, exercise or finding. Leave unknowns pending. Keep failed attempts alongside retests.

| Role | Approved identity | Scope and authorization reference | Approved by and UTC | Participation confirmation and UTC | Independence or authority evidence |
|---|---|---|---|---|---|
| Reviewer | Pending | Pending | Pending | Pending | Pending |
| Administrator | Pending | Pending | Pending | Pending | Pending |

| Exercise | Agreed target and unit | Actual and unit | Start and end UTC | Witness | Signed evidence reference and digest |
|---|---|---|---|---|---|
| RPO | Pending | NOT_RUN | — | — | — |
| RTO | Pending | NOT_RUN | — | — | — |
| Alert acknowledgement | Pending | NOT_RUN | — | — | — |
| Workload and latency | Pending | NOT_RUN | — | — | — |

For each test record gate, case ID, exact commit, artifact and configuration digests, environment and versions, sanitized command, UTC timestamps, expected and actual result, exit code, pass/fail/skip totals, evidence digest and signer. Record BLOCKED or NOT_RUN with reason where no exit code exists.

| Finding | Severity and impact | Evidence | Remediation SHA | Independent retest | Closure |
|---|---|---|---|---|---|
| Q-01 | Untriaged SQLite cleanup warning | C7 regression log, details below | Pending | NOT_RUN | Open |

### Q-01 · Regression hygiene

C7 implementation `7b680858218b296422a94f16da3c67f1de834448` reported 262 passed, zero failed, zero skipped, five warnings. During tests/test_audit.py::TestAuditTrail::test_run_create_is_audited_with_project_attribution, pytest reported PytestUnhandledThreadExceptionWarning. An aiosqlite worker attempted call_soon_threadsafe after the event loop closed. The reporting test does not establish which fixture owned the connection. This warning concerns the SQLite test process. PostgreSQL recovery is a separate claim.

Use the [C7 environment and commands](../WF-002-C7/commands.log) in a disposable checkout. Repeat the audit test alone, then the original suite order with `-W error::pytest.PytestUnhandledThreadExceptionWarning`. Trace fixture connection closure and engine disposal before loop teardown. Record reproduction frequency and teardown traces. Close only after a scoped fix with focused and full regression evidence, or documented isolation with reviewer disposition. Do not suppress the warning or call the suite clean.

## Integrity check at frozen C7

Linux x86_64, Git 2.56.1, GNU coreutils 9.7, commit `8516b49f07d63520d83b3d3f443149a519bdd613`. From the repository root in Bash run

```bash
set -e
for packet in WF-RELEASE-002-B WF-RELEASE-002-C WF-002-C6 WF-002-C7; do
  (cd "docs/pilot/evidence/$packet" && sha256sum -c SHA256SUMS --quiet)
done
git diff --name-status 7fab4af59ede328a20a60960d9d367694ac196af 8516b49f07d63520d83b3d3f443149a519bdd613
```

Each manifest command returned 0. B had 12 matches, C had 6, C6 had 7 and C7 had 8. Total 33 passed, 0 failed, 0 skipped. The diff inventory command returned 0. Checksums establish file consistency only. No external qualification or application regression was executed in this documentation change.
