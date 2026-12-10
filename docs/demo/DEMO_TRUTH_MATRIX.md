# Demo Truth Matrix — 13 December 2026 demonstration

**Worktree:** `C:\Users\21330\Documents\workflo-demo`, branch `demo/13-dec-2026`, base `17aa0613e07539c9de2b0d53bdeffb121a6d3692`.
**Authority:** D-AUTH-1 (docs/pilot/DECISIONS-AND-STATUS.md). Codex/GPT-6 sole production writer for this cycle.
**Date of last revision:** 2026-12-10 (Gate 3, mid-implementation).

Rule: a capability is `implemented` only with a real code path AND passing test evidence recorded below.
No capability is `implemented` merely because a schema, mock, interface or plan exists.

| Capability | Classification | Code path | Test evidence | Notes |
|---|---|---|---|---|
| Agent identity | **implemented (SQLite-tested pending)** | `apps/control-plane/app/db/models.py` (`AgentIdentity`), `apps/control-plane/app/services/agent_identity_service.py` | Test in `test_assurance_slice.py` — writer in progress; not yet run | Ed25519 public-key registration, project-scoped, revocation |
| Action Contract | **implemented (SQLite-tested pending)** | `models.py` (`ActionContract` + partial unique index for one approved version) | as above | `contract_digest` computed on insert; `require_qa_evidence` flag present |
| Signed action request | **implemented (SQLite-tested pending)** | `apps/control-plane/app/services/action_service.py` (canonical request string, Ed25519 verify) | as above | Canonical string binds project, operation, scope, params digest, nonce, timestamp |
| Admission and authorization | **implemented (SQLite-tested pending)** | `action_service.admit_action` — agent status/expiry, signature, contract match, scope subset, nonce replay | as above | Rejected actions persisted with truthful reason |
| Customer-side execution | **simulated** | Demo runs admission→reconciliation only; no deployment adapter on this base | none | Disclosed on screen as simulated in demo run-of-show |
| Independent observation | **implemented (input-only)** | `models.py` (`Observation`), observations endpoint in `apps/control-plane/app/api/v1/assurance.py` (in flight) | as above | Observer payloads are supplied by demo fixture, NOT a real customer observer runner |
| Reconciliation | **implemented (SQLite-tested pending)** | `apps/control-plane/app/services/reconciliation_service.py` (pure `evaluate()`, deterministic) | as above | Rewrite of broken snapshot service; verdicts: consistent/inconsistent/pending/indeterminate |
| Evidence and receipt verification | **implemented (SQLite-tested pending)** | `signer_service.py` (planned), `Receipt`/`SignerKey` models, Ed25519 DSSE-style envelope, `verify_receipt` | as above | Dev keys gated by `WORKFLO_SIGNER_DEV_KEYS=1`; production custody is Vault/HSM per Master Plan §15.1 |
| Console representation | **incomplete** | `apps/dashboard/app/page.tsx` unchanged on this base | none | Demo will show API-level flow; console screens are a Day-2 stretch, not a claim |
| Firecracker/KVM execution | **out of scope (blocked)** | `worker/` exists on base but Gate B not accepted | none | Excluded from demo per Master Plan §19.1 |
| PostgreSQL acceptance | **blocked** | `WORKFLO_TEST_POSTGRES_URL` unset; no psql/Docker in env | none | SQLite tests are dev evidence only |
| CP001-A token hardening | **blocked / NOT_STARTED** | per Master Plan §11.5 | none | Not part of demo |
