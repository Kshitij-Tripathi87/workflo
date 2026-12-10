# CP001-A — OAuth token storage, rotation, and device-flow atomicity

**Status:** READY — owner decisions are recorded and the acceptance contract is frozen for implementation planning. **Implementation status remains NOT_STARTED.**  
**Decision recorded:** 10 December 2026  
**Baseline:** `main` at `2ff95ee7ccaf18700d67bdaa6f59f1ca29f13402`  
**Tier:** 3 security change — independent GPT-6 review and the human/security review required by the execution runbook remain mandatory.

## 1. Owner decisions and invariants

### 1.1 Legacy refresh-token cutover: revoke

The selected transition is **revoke**, not dual-read and not lazy upgrade.

At the controlled CP001-A cutover, every refresh credential issued before the cutover must become unusable, regardless of whether it was issued through `/oauth/*` or `/v1/auth/*`, and regardless of whether its stored verifier is an unsealed PBKDF2 value or an existing `wfenc1:` envelope.

- Mark every pre-cutover refresh credential as refresh-revoked in the database.
- Do not backfill an HMAC lookup digest for a legacy refresh token. The raw token is unavailable and the salted PBKDF2 verifier cannot be reversed.
- Do not attempt a bounded legacy refresh scan or lazy upgrade.
- A client presenting a pre-cutover refresh token receives the route's normal invalid-grant response and must complete the supported authentication/device flow to obtain a new pair.
- Do not delete legacy token rows as part of this transition; retain the audit/lifecycle record under existing retention rules.

**Refresh-only revocation is required.** The current `OAuthToken` model stores access and refresh credentials in one row and has a pair-wide `revoked_at`. The migration must add an explicit refresh-only revoked state (or an equivalent representation with the same semantics). Setting the pair-wide `revoked_at` on every legacy row is not an acceptable substitute, because this decision does not authorize early invalidation of otherwise-valid access tokens. Existing access tokens retain their current expiry and revocation behavior and may not be renewed with a pre-cutover refresh token.

### 1.2 Route compatibility: retain both prefixes

- `/v1/auth/*` remains the canonical supported authentication/device-flow API. The Go CLI migration to it is CP001-B, not a reason to remove the old routes in CP001-A.
- `/oauth/*` remains an active compatibility surface. **CP001-A must not retire, remove, disable, redirect, or make the routes development-only.**
- Both route families must delegate to one shared token service and one consistent token-storage/lifecycle implementation.
- Preserve each route family's existing wire contract. In particular, keep the `/v1/auth` error/detail shape and the `/oauth` RFC-style `error` / `error_description` response shape through router-level mapping.
- New credentials issued through either prefix must be usable and revocable through either prefix.
- Retirement of `/oauth/*` is out of scope and is not an acceptance criterion. Any future retirement requires a separate explicit decision after consumer inventory and observed usage evidence.

### 1.3 Other fixed implementation decisions

- Use indexed, deterministic HMAC lookup digests for newly issued access and refresh credentials. Use domain separation between access and refresh digests.
- The lookup secret is dedicated to token lookup; it is not `jwt_secret`. Store a key version with lookup records and support a controlled overlap during lookup-key rotation. Production startup must fail closed when required lookup-key configuration is missing or invalid.
- Keep one authenticated-at-rest representation for newly issued token verifiers, using the existing envelope convention. Detect the existing `wfenc1:` format explicitly; do not guess the representation by catching decrypt/parse exceptions.
- New token pairs receive an explicit family identifier. Refresh rotation is one-time and atomic. Reuse of an already-consumed/revoked refresh token revokes the entire family.
- Device-code exchange is also one-time and atomic; two concurrent exchanges must not mint two token pairs.
- Do not store raw access or refresh tokens in the database, logs, traces, test output, or evidence.
- Use the repository's established schema/bootstrap migration convention. Do not introduce Alembic solely for this task without a separate architecture decision.

## 2. Scope

### In scope

1. Shared token service used by both `/v1/auth/*` and `/oauth/*`.
2. Unified secure token-verifier storage, indexed access/refresh lookup, lookup-key configuration/versioning, and database constraints/indexes.
3. Refresh-only revocation state for the legacy cutover, plus pair/family revocation semantics for new credentials.
4. Atomic refresh rotation, replay detection, family revocation, logout/revoke consistency, and atomic device-code exchange.
5. Router-level compatibility mapping for request/response and error semantics.
6. Migration, rollback guidance, PostgreSQL integration tests, security tests, evidence, and independent review.

### Out of scope

- Removing or retiring `/oauth/*`.
- The Go CLI switch from `/oauth/*` to `/v1/auth/*` (CP001-B).
- CP001-C usage inventory/retirement analysis.
- Changes to production credentials, signing keys, customer data, production database, deployment, or release.
- Firecracker/KVM Gate B, paid cloud services, and unrelated `/v2` work.

## 3. Migration and operational contract

1. Start from a clean, isolated implementation worktree pinned to the agreed base SHA. Preserve the existing dirty working tree and its protected snapshot; do not reset, clean, stash, overwrite, or reuse the merge-conflicted worktree.
2. Use a local PostgreSQL test service with separate schema-owner and application-runtime roles. The runtime role must be `NOSUPERUSER` and `NOBYPASSRLS`. SQLite-only evidence is insufficient for acceptance.
3. Quiesce/drain token-issuing and refresh writes for the cutover. Apply the additive schema migration and mark every pre-cutover refresh credential refresh-revoked before resuming authentication traffic.
4. The legacy revocation update must not set pair-wide `revoked_at` solely to invalidate refresh credentials. Existing access-token expiry and pair-wide revocation semantics remain intact.
5. The migration must be repeat-safe and auditable. It must not require raw legacy tokens, invent lookup digests for them, delete token history, or silently re-enable revoked refresh credentials.
6. Rollback is forward-safe: retain additive schema and legacy refresh-revocation state. Do not restore the validity of pre-cutover refresh credentials. A rollback may require affected clients to authenticate again; it must not weaken revocation or reintroduce an unbounded unauthenticated refresh scan.
7. No cloud spend is required or authorized for CP001-A.

## 4. Acceptance criteria

CP001-A is accepted only when every criterion below is evidenced.

### A. Shared service and route compatibility

- [ ] Both route prefixes call the same token lifecycle service; there is no duplicate token-rotation or token-storage implementation.
- [ ] Both prefixes create new token pairs using the same storage representation and indexed lookup scheme.
- [ ] A token issued through either prefix can be refreshed/revoked through the other prefix, subject to normal client/scope rules.
- [ ] Existing route-specific success and error wire formats remain compatible, including invalid-client, invalid-grant, denied, expired, and revoked outcomes.
- [ ] Regression tests prove the `/oauth/*` endpoints remain registered, enabled, and functional for new authentication/device-flow operations. No acceptance step removes or deprecates them.

### B. Legacy refresh-token revocation

- [ ] A PostgreSQL migration identifies every pre-cutover refresh credential, including records created through both route prefixes and both historical storage representations.
- [ ] Every such refresh credential is rejected after cutover, including tokens whose previous verifier used a bare PBKDF2 hash and tokens whose verifier used the `wfenc1:` envelope.
- [ ] The migration uses a refresh-only revocation state; pre-cutover access tokens remain valid only under their existing expiry and revocation rules.
- [ ] No legacy refresh-token HMAC digest is fabricated or backfilled, and no legacy refresh-token PBKDF2 scan or lazy-upgrade path remains.
- [ ] A legacy refresh attempt through either route prefix fails with that route's compatible invalid-grant response and does not mint a successor.
- [ ] The cutover is repeat-safe; rerunning the migration does not restore or change the validity of already-revoked credentials.

### C. Indexed credential lookup and storage

- [ ] New access and refresh credentials have domain-separated HMAC lookup digests and the necessary indexed/unique constraints.
- [ ] Lookup-key material is distinct from JWT signing material; key versioning and rotation behavior are tested.
- [ ] Missing, malformed, or unavailable production lookup-key configuration fails closed at startup.
- [ ] A lookup resolves the candidate by indexed digest and verifies the stored verifier without a full-table scan. New-token access and refresh paths do not execute table-wide PBKDF2 loops.
- [ ] Existing pre-cutover access-token validation remains user-scoped and is bounded by the existing access-token expiry/revocation rules until those tokens expire; it must not regress to a cross-user/global table scan.
- [ ] New token verifiers use one explicit authenticated-at-rest representation. Legacy `wfenc1:` versus bare-hash handling is prefix/format-driven, not exception-driven.

### D. Atomic lifecycle and replay

- [ ] A successful refresh consumes exactly one refresh credential and creates exactly one successor in one database transaction.
- [ ] Concurrent refresh attempts against the same credential cannot create multiple valid successors. The losing/replayed attempt is rejected and triggers the specified family-wide revocation.
- [ ] Reuse of a consumed or revoked new-format refresh token revokes every credential in its family, including descendants, and records a redacted audit event.
- [ ] Logout/revoke through either route prefix invalidates the same shared credential/family state.
- [ ] Device-code exchange uses a row lock or conditional state transition so only one concurrent exchange can mint a token pair; repeated, denied, expired, or already-consumed codes cannot mint credentials.
- [ ] Failure injection around consume, successor creation, and commit proves there is no partially rotated state or duplicate live successor.

### E. PostgreSQL, security, and evidence

- [ ] Required migration, idempotency, rollback-safety, lookup, RLS/role, and concurrency tests run against real PostgreSQL.
- [ ] Tests use separate DDL-owner and runtime roles; the runtime role is verified as `NOSUPERUSER NOBYPASSRLS`.
- [ ] SQLite tests may remain useful for fast unit coverage but are not counted as PostgreSQL acceptance.
- [ ] Logs, traces, audit events, test artifacts, and committed evidence contain no raw tokens, lookup keys, encryption keys, or other secrets.
- [ ] Independent GPT-6 review is completed, and the mandatory human/security review signs off on this Tier-3 change. The implementer does not self-approve the security change.
- [ ] The exact base/head SHAs, changed paths, migration identifier, PostgreSQL role configuration (without secrets), test commands, exit codes, pass/fail/skip counts, and evidence hashes are recorded.

## 5. Required test matrix

At minimum, exercise the following on PostgreSQL:

| Area | Required cases |
|---|---|
| Legacy cutover | Bare PBKDF2 refresh verifier; `wfenc1:` refresh verifier; records from both route prefixes; idempotent rerun; old refresh rejected on both prefixes |
| Access compatibility | Pre-cutover access token remains valid until its existing expiry unless previously revoked; expired and pair-revoked access tokens fail |
| New storage | New access/refresh lookup; unknown digest; wrong token; wrong lookup-key version; missing key configuration; key rotation overlap |
| Cross-route compatibility | Issue via `/oauth`, refresh/revoke via `/v1/auth`; issue via `/v1/auth`, refresh/revoke via `/oauth`; response-shape regressions |
| Rotation | Normal rotation; refresh replay; two simultaneous refreshes; family revocation across multiple generations; logout/revoke |
| Device flow | One exchange; duplicate exchange; concurrent exchange; denied, expired, and invalid code |
| Failure atomicity | Failure before consume; failure after consume but before successor insert; failure at commit; retry after rollback |
| Operational safety | Runtime DB privileges; migration repeat; rollback without credential resurrection; secret-canary scan |

## 6. Entry gates and current execution state

The following are implementation-entry prerequisites, not reasons to weaken the security acceptance criteria:

- D-AUTH-1 is confirmed: `/v1/auth/*` is canonical; both prefixes remain compatible and share one service/storage; the Go CLI migrates in CP001-B; `/oauth/*` is not retired by CP001-A.
- Use the clean task worktree pinned to `2ff95ee7ccaf18700d67bdaa6f59f1ca29f13402` (or a separately reviewed successor SHA) and verify the protected snapshot before work begins.
- Provision a local PostgreSQL test database and distinct owner/runtime roles. The previously reported environment had `WORKFLO_TEST_POSTGRES_URL` unset, `psql` absent, and Docker absent; this must be rechecked in the task worktree.
- CP001-A remains **NOT_STARTED** until the implementation agent begins after these prerequisites are satisfied. This document update is not evidence that code, migrations, PostgreSQL tests, or security review have passed.

## 7. Handoff and sequencing

- **CP001-A:** implement this contract, run the complete acceptance matrix, and obtain independent plus human/security review.
- **CP001-B:** only after CP001-A acceptance, migrate the Go CLI to `/v1/auth/*` and verify device flow, refresh, logout, and revocation. Keep `/oauth/*` compatibility routes live.
- **CP001-C:** any future route-retirement discussion is separate and deferred until consumer inventory and measured usage evidence exist. This contract grants no retirement authority.
