# WF-RELEASE-002-B | 12 December 2026

**LOCAL_INTEGRATION · G2 passed · G3 passed in the simulated runner protocol.** Independent review pending. Draft [#127](https://github.com/Kshitij-Tripathi87/workflo/pull/127) targets pilot/release-002-a. No merge, deployment or isolation approval.

| Reference | Value |
|---|---|
| Frozen A, draft #126 | 5c1481e304073ddcb5356ad1e2f3b1f9c3507239 |
| Tested B, pilot/release-002-b | 39b4c2f408016fda2e355d282293724767e6c6f4 |
| Worktree | wf002b, Linux x86_64, disposable PostgreSQL 16.2 |
| Change scope | [Exact paths through tested commit](paths.txt), plus this evidence directory |
| Decisions | [Owner contract and audit](../WF-RELEASE-002-B0/CONTRACT.md), 12 December. Generated schema mirrors and CI drift check included. |

## Reproduction

[Commands](commands.log) and [versions](versions.txt) cover the local runs. The focused invocation and the full suite used identical test files. The full run started while GitHub synchronized the test-only commit. The local Git tree matched the remote commit. Each invocation used a fresh database. Bootstrap ran twice for the regression run. [PostgreSQL inventory](postgres.txt) lists migration hashes, role superuser and BYPASSRLS flags and policies. The non-owner workflo_runtime used project-scoped transactions with app.dispatch_project, workspace actor checks and RLS. wf_owner applied migrations. No customer data.

| Test at tested B | Exit | Passed | Failed | Skipped | Not run |
|---|---:|---:|---:|---:|---:|
| Runner control on PostgreSQL | 0 | 7 | 0 | 0 | 0 |
| Full control plane including those seven, 56.06 s | 0 | 243 | 0 | 0 | 0 |
| Ruff, schema check, strict TypeScript, diff hygiene | 0 each | 4 | 0 | 0 | 0 |

[JUnit](junit.xml) preserves individual results with hostname redacted. Four suite warnings cover AnyIO and pytest deprecations, Starlette test client, TestRun collection and iterator parametrization. Pytest-asyncio also warned about the default fixture loop scope. During test development, using a single login address hit HTTP 429 before the burst (6 passed, 1 failed, 0 skipped, exit 1 on an uncommitted fixture based on cfa6c0c8adf8d1b54ecaae352ace47042b87f1c9, same focused command). The corrected fixture uses separate simulated login addresses with rate limits intact. No submission retries.

## G2 | Authenticated admission

A single loopback Uvicorn server received 50 barrier-synchronized HTTP requests from 12 synthetic developer accounts with grants on one project. One additional owner provisioned the workspace. [Admission ledger](admission.json) records index, request ID, milliseconds, HTTP code and response, then the matching run, attempt, intent and event IDs read via another database engine.

- HTTP 201 for 50/50. Zero failures, retries, duplicate logical runs or orphans. Nearest-rank p50 was 1139.58 ms and p95 was 1562.03 ms. This is a local measurement with no production throughput claim.
- Each of the four tables held 50 rows for the project. All 50 joined tuples matched the responses. Injecting failure after intent flush left all four empty in the rollback case.
- Five concurrent identical submissions returned one 201 and four 200s for a single run. Reordered fields replayed. A changed commit returned 409 and overflow returned 429. Outsider reads and submissions returned 404.
- The [A diagnostic](../WF-RELEASE-002-B0/baseline.json) exposed foreign key error 23503 on v1. Ordered flushes and reading before transaction context expiry restored [50 joined records](../WF-RELEASE-002-B0/ordered.json). Legacy v1 retains its original replay semantics. The changed-body conflict applies to v2.

## G3 | Simulated runner and host

[Trace](scheduler.jsonl) records 12 competing claim requests across three signed identities with two slots each. Six unique attempts were assigned. Requests used independent scheduling transactions within one application process. A separate transaction held the oldest eligible row. FOR UPDATE SKIP LOCKED selected the next job, returned no assignment while the head remained locked and recovered the original after rollback.

- Runner-held Ed25519 proofs bind method, path, body digest, project and request key. The client uses 30-second proofs. Tests cover enrollment reuse, replay, drain, rotation and revocation.
- Leases last 60 seconds with a 15-second heartbeat interval. The test moved the expiry into the past in PostgreSQL. Recovery after signed host acknowledgement produced a new attempt and advanced generation 1 to 2. All 20 invalid heartbeat, event, artifact metadata, complete and fail calls returned 409.
- Only transient failures may retry, up to three total attempts. Assigned cancellation waits for a separate host key to attest termination and teardown. Expiry processing occurs on claim or teardown. Missing host confirmation keeps capacity reserved. QA, execution and trust are distinct. Trust remains unknown.

## Outstanding gates

Independent identity, RLS and runner review has no assigned reviewer recorded here. No self-approval. Multi-process failover and sustained load remain untested. The pull client relies on a supplied handler. Source acquisition, application execution, artifact bytes, physical teardown verification, signing and offline verification are outside this protocol trial. No guest ran. D/E real KVM acceptance is BLOCKED pending an authorized dedicated x86_64 Linux host and administrator. Pilot and production remain blocked.
