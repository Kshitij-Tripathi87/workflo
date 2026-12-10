# Demo Truth Matrix — 13 December 2026 demonstration

**Worktree:** `C:\Users\21330\Documents\workflo-demo`, branch `demo/13-dec-2026`, base `17aa0613e07539c9de2b0d53bdeffb121a6d3692`.
**Authority:** D-AUTH-1 (docs/pilot/DECISIONS-AND-STATUS.md). Codex/GPT-6 sole production writer for this cycle.
**Date of last revision:** 2026-12-10 (Gate 4 verification).

Rule: a capability is `implemented` only with a real code path AND passing test evidence recorded below.
No capability is `implemented` merely because a schema, mock, interface or plan exists.

## Running the demonstration

The local entry point is the test-backed API walkthrough documented in
[`DEMO_GUIDE.md`](DEMO_GUIDE.md), with the presentation sequence in
[`RUN_OF_SHOW.md`](RUN_OF_SHOW.md). The assurance vertical slice does not
currently provide a standalone `apps/control-plane/scripts/run_demo.py` or an
interactive deployment console. The tests use FastAPI's in-process
`TestClient` and temporary SQLite databases; a separately running Uvicorn
server is not required for this walkthrough.

Receipt verification in this slice is exercised through the service-level
`verify_receipt` function. It is not evidence of a separately deployed offline
verifier. Keep that distinction explicit in the presentation.

| Capability | Classification | Code path | Test evidence | Notes |
|---|---|---|---|---|
| Agent identity | **implemented (SQLite-tested)** | `apps/control-plane/app/db/models.py` (`AgentIdentity`), `apps/control-plane/app/services/agent_identity_service.py` | `test_assurance_slice.py` — 10 passed ×3 consecutive runs (2026-12-10, exit 0); full control-plane suite 195 passed, 1 skipped (verified 2026-12-10) Ed25519 public-key registration, project-scoped, revocation |
| Action Contract | **implemented (SQLite-tested)** | `models.py` (`ActionContract` + partial unique index for one approved version) | as above | `contract_digest` computed on insert; `require_qa_evidence` flag present |
| Signed action request | **implemented (SQLite-tested)** | `apps/control-plane/app/services/action_service.py` (canonical request string, Ed25519 verify) | as above | Canonical string binds project, operation, scope, params digest, nonce, timestamp |
| Admission and authorization | **implemented (SQLite-tested)** | `action_service.admit_action` — agent status/expiry, signature, contract match, scope subset, nonce replay | as above | Rejected actions persisted with truthful reason |
| Customer-side execution | **simulated** | Demo runs admission→reconciliation only; no deployment adapter on this base | none | Disclosed on screen as simulated in demo run-of-show |
| Independent observation | **implemented (input-only)** | `models.py` (`Observation`), observations endpoint in `apps/control-plane/app/api/v1/assurance.py` | as above (observation recording exercised with fixture payloads) | Observer payloads are supplied by demo fixture, NOT a real customer observer runner |
| Reconciliation | **implemented (SQLite-tested)** | `apps/control-plane/app/services/reconciliation_service.py` (pure `evaluate()`, deterministic) | as above | Rewrite of broken snapshot service; verdicts: consistent/inconsistent/pending/indeterminate |
| Evidence and receipt verification | **implemented (SQLite-tested)** | `signer_service.py`, `Receipt`/`SignerKey` models, Ed25519 receipt envelope, `verify_receipt` | `test_receipt_sign_verify_and_tamper` | Service-level signature verification and tamper detection are tested; no standalone offline verifier is demonstrated. Dev keys gated by `WORKFLO_SIGNER_DEV_KEYS=1`; production custody is Vault/HSM per Master Plan §15.1 |
| Console representation | **incomplete** | `apps/dashboard/app/page.tsx` unchanged on this base | none | Demo will show API-level flow; console screens are a Day-2 stretch, not a claim |
| Firecracker/KVM execution | **out of scope (blocked)** | `worker/` exists on base but Gate B not accepted | none | Excluded from demo per Master Plan §19.1 |
| PostgreSQL acceptance | **blocked** | `WORKFLO_TEST_POSTGRES_URL` unset; no psql/Docker in env | none | SQLite tests are dev evidence only |
| CP001-A token hardening | **blocked / NOT_STARTED** | per Master Plan §11.5 | none | Not part of demo |
