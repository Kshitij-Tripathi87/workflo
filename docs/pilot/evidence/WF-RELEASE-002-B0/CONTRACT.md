# B0 / B1 · PostgreSQL admission and runner control

Frozen base 5c1481e304073ddcb5356ad1e2f3b1f9c3507239, stacked on pilot/release-002-a. Owner approved the additive v2 API, runner-held Ed25519 request credentials, replay protection, 60-second leases and 15-second heartbeats on 12 December 2026. Only classified transient failures may retry. Cancellation needs host termination and teardown confirmation. No other draft decisions or production security approvals implied.

Allowed changes cover apps/control-plane dispatch, database, additive migrations, FastAPI routes, settings and tests, packages/workflo-schema control contracts, worker/src/workflo_worker_host control client, and docs/pilot/evidence. Preserve /v1 wire compatibility and existing TestRun, RunAttempt, DispatchOutbox. Leave #125, #126, the desktop, Cortex, agents, KVM, guest and receipt signing untouched.

Audit findings at the base
- DispatchService.create_run_durable stages three models without mapped ordering and refreshes after commit clears the RLS context. PostgreSQL diagnostic returned 23503 on all 50 attempts.
- claim_outbox conditionally updates candidates. The compatibility dispatcher calls the local executor. Expiry recovery reopens the old row and completion checks no generation. Reserve separate runner states inside the same outbox. No strict work goes to that executor.
- Reuse app/api/v1/workspaces authorization, owner SQL ledger, canonical bytes and existing lifecycle outcomes. worker/src/workflo_worker_host/assignment.py and admission.py concern execution and host capability checks. No control-plane simulation may assert strict eligibility.

Exit requires 50 unique authenticated admissions without retries, evidence of atomic persistence, canonical replay and conflict, quota and tenant negatives, concurrent claims, replay-resistant runner authentication, fenced writes, bounded retries, expiry recovery, cancellation and separate trust. User bearer tokens never serve as runner credentials. Only approved operator hardware can supply real KVM evidence. Owner confirms no such host or administrator is currently authorized. Independent review of A and B remains open.
