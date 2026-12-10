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
- The existing schema bootstrap is not sufficient for an upgrade of an existing database: `Base.metadata.create_all()` creates missing tables but does not add columns to existing ones. Implement the minimal versioned/checksummed PostgreSQL SQL migration runner and migration ledger specified in §7.3, invoked by the schema-owner bootstrap path. Do not introduce Alembic solely for this task.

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

## 7. Executable implementation handoff

This section is normative. A PR that only changes documentation does not satisfy CP001-A. The implementation PR must use the allowlist, migration behavior, CI requirements, and evidence contract below.

### 7.1 Worktree and branch

- Use one clean Codex CLI implementation worktree on a task branch, starting from `2ff95ee7ccaf18700d67bdaa6f59f1ca29f13402` unless the owner-approved implementation branch has a reviewed successor base.
- Verify the protected baseline snapshot hashes before touching the implementation worktree. Never reuse the dirty checkout or the merge-conflicted integration worktree.
- Codex CLI is the only production writer. GPT-6 is review-only. Do not create parallel code-writing branches for another model.
- Keep the implementation on its task branch and PR. Do not merge to `main`, deploy, release, or mutate production systems.

### 7.2 Change allowlist

Expected implementation paths (new paths are explicitly marked):

- `apps/control-plane/app/api/v1/auth.py`
- `apps/control-plane/app/api/oauth.py`
- `apps/control-plane/app/services/oauth_token_service.py` (new shared service)
- `apps/control-plane/app/core/config.py`
- `apps/control-plane/app/core/startup_guards.py`
- `apps/control-plane/app/core/security.py` (required to route new access-token validation through indexed HMAC lookup while preserving only the bounded legacy-access bridge)
- `apps/control-plane/app/db/models.py`
- `apps/control-plane/app/db/bootstrap_schema.py`
- `apps/control-plane/app/db/migration_runner.py` (new, minimal versioned-SQL runner; do not introduce Alembic as part of this task)
- `apps/control-plane/db/migrations/20261210_001_cp001_a_token_lifecycle.sql` (new, additive migration)
- `apps/control-plane/Dockerfile` (only if required to package the versioned SQL migration into the control-plane image)
- `apps/control-plane/tests/test_auth.py`
- `apps/control-plane/tests/test_envelope.py`
- `apps/control-plane/tests/test_identity_binding.py`
- `apps/control-plane/tests/test_startup_guards.py` (lookup-key configuration and fail-closed startup cases)
- `apps/control-plane/tests/test_security.py` (new indexed access lookup and bounded legacy-access compatibility cases)
- `apps/control-plane/tests/test_oauth_token_service.py` (new)
- `apps/control-plane/tests/test_postgres_oauth_token_lifecycle.py` (new, real PostgreSQL)
- `apps/control-plane/tests/test_postgres_rls_integration.py` (only if shared PostgreSQL fixture/role setup must be corrected)
- `apps/control-plane/tests/conftest.py` (only for scoped fixtures)
- `.github/workflows/control-plane.yml` (mandatory PostgreSQL service/owner-runtime-role setup and zero-skip assertion)
- `docs/pilot/evidence/CP001-A/**` (new test/evidence packet)
- `docs/pilot/DECISIONS-AND-STATUS.md` (status/evidence update)

No changes to `apps/dashboard/`, `apps/workflo-cli-go/`, `frontend/`, `backend/`, `worker/`, `apps/worker-engine/`, unrelated `/v2` work, production credentials, signing keys, customer data, or deployment configuration. Any necessary path outside this allowlist must be justified in the implementation PR before it is changed; do not broaden scope silently.

### 7.3 Required persistent state and migration behavior

The current `oauth_tokens` row contains both access and refresh verifiers and one pair-wide `revoked_at`. The migration and service must implement these distinct semantics:

- Add an explicit `token_format_version` (legacy rows are version 0; newly issued rows are version 1), nullable indexed HMAC lookup digests for new access and refresh tokens, and the lookup-key version. Enforce that every version-1 row has both digests, a valid key version, and a family ID; use a unique constraint/index for each digest namespace. Legacy rows retain NULL lookup digests; never fabricate or backfill them.
- Add a stable `family_id` for new token pairs, retained across every descendant produced by rotation.
- Add explicit refresh-only state sufficient to distinguish cutover-revoked and consumed credentials (for example `refresh_revoked_at` and `refresh_consumed_at`, or an equivalent constrained status representation).
- Keep pair-wide `revoked_at` semantics for existing access-token revocation. During the legacy cutover, set refresh-only revocation state; do not set pair-wide `revoked_at` solely to revoke legacy refresh tokens.
- New refresh rotation remains transactional: atomically consume the old refresh credential, insert exactly one successor with the same family, and preserve the current pair-wide access revocation behavior. A replay of a consumed/revoked new-format refresh credential revokes every row in that family.
- Device-code exchange claims the code and inserts the token pair in one transaction, using PostgreSQL row locking or a conditional state transition. A concurrent second exchange must not mint a token pair.
- HMAC lookup uses a dedicated secret independent of `JWT_SECRET` and the envelope KEK, with an active key version and a bounded overlap set for rotation. Creation uses only the active key; lookup computes only the configured bounded versions. Retain each previous key until every access-token and refresh-token lookup record referencing that version has passed its own expiry plus clock-skew allowance, including consumed/revoked refresh records that must remain discoverable for replay detection. Before removal, query and record a zero-unexpired-reference count. If an emergency requires earlier retirement, explicitly revoke every affected token pair/family (including associated access tokens) first and prove zero unexpired references remain. Never silently fall back to a table scan: raw tokens are not stored, so old digests cannot be recomputed. Startup fails closed in production if the key set/version is missing, malformed, duplicated, or unusable.
- A new-format lookup first selects by indexed digest and then verifies the stored authenticated-at-rest verifier. Protect each new-format PBKDF2 verifier with the owning organization's active DEK. The existing envelope helper passes through plaintext when org_id is absent or encryption is disabled; the new token service must reject issuance before inserting or returning tokens unless it has a valid organization context and usable encryption. Never allow the new-format path to inherit that plaintext fallback. Existing pre-cutover access tokens may continue the existing user-scoped verification path only until their existing expiry/revocation boundary; that query must filter to version-0 rows, the verified JWT subject, unrevoked rows, and unexpired access tokens. Record the latest pre-cutover access-token expiry plus the documented clock-skew allowance, then remove the version-0 verifier path after that deadline. No new-token access or refresh operation may perform a PBKDF2 scan.

**Migration convention correction:** the checked-in control-plane tree has `bootstrap_schema.py` / `create_all` and an RLS SQL file, but no versioned schema-migration runner. `create_all` does not ALTER existing tables. Implement the smallest explicit versioned SQL runner needed for this migration: serialize application with a PostgreSQL advisory lock, record migration version and SHA-256 checksum in a migration ledger, execute the migration transactionally, fail on checksum drift, and make repeat application a no-op. Run it with the schema-owner DSN only; never with the runtime DSN. Keep the SQL additive and forward-safe. The rollback procedure must not drop the new state or reactivate pre-cutover refresh credentials.

Cutover procedure:

1. Put token mutation endpoints on both prefixes into maintenance mode, stop and drain all in-flight issuance/refresh/device-code exchanges, and stop every old control-plane instance. Verify no old revision can receive traffic, autoscale back in, or restart against the upgraded database.
2. Capture and persist one UTC cutover timestamp after all writes have drained; capture the pre-cutover oauth_tokens row count.
3. Apply the versioned migration as schema owner. Mark all pre-existing oauth_tokens rows refresh-revoked, regardless of whether their verifier is bare PBKDF2 or `wfenc1:`. Keep pair-wide revoked_at unchanged. Record the cutover marker and migration version/checksum transactionally.
4. On the first application, verify the number of newly marked rows equals the pre-cutover row count, verify all pre-cutover rows are refresh-revoked, verify zero legacy refresh credentials remain usable, and verify access-token rows were not pair-revoked by this update. On a repeat run, verify the migration ledger no-ops and the revocation invariant still holds; do not require a nonzero update count.
5. Start only the new application build with validated lookup-key configuration. Smoke-test both route families, legacy-refresh rejection, and legacy-access continuity. Resume token traffic only after every serving instance is the new revision and the verification transaction has committed. Never roll back to or restart the old application revision. Record the timestamp, counts, migration version/checksum, and evidence hash; do not log raw tokens or secret material.

### 7.4 Exact verification and CI requirements

Run commands from `apps/control-plane/` after installing the repository's declared local dependencies (including the local schema/utils/executor packages):

```bash
# Run from apps/control-plane/. The owner DSN is used only for schema bootstrap/migrations.
DATABASE_URL="$OWNER_DSN" python -m app.db.bootstrap_schema

# Run PostgreSQL acceptance as the non-owner runtime role; this selection must report zero skips.
WORKFLO_TEST_POSTGRES_URL="$RUNTIME_DSN" python -m pytest -q -rs --junitxml=/tmp/cp001-a-postgres.xml tests/test_postgres_oauth_token_lifecycle.py tests/test_postgres_rls_integration.py
python -c 'import xml.etree.ElementTree as ET; root=ET.parse("/tmp/cp001-a-postgres.xml").getroot(); skipped=sum(1 for case in root.iter("testcase") if case.find("skipped") is not None); assert skipped == 0, f"PostgreSQL suite had {skipped} skipped tests"'

# Fast regression tests and the complete control-plane suite (keep the runtime DSN set).
python -m pytest -q tests/test_auth.py tests/test_envelope.py tests/test_identity_binding.py tests/test_oauth_token_service.py
WORKFLO_TEST_POSTGRES_URL="$RUNTIME_DSN" python -m pytest -q
python -m compileall -q app tests
```

The PostgreSQL workflow must install the control-plane PostgreSQL extra (`pip install -e "./apps/control-plane[dev,postgres]"`), provision a disposable PostgreSQL service, create separate schema-owner and runtime roles, prove the runtime role is `NOSUPERUSER NOBYPASSRLS` and is not table owner, run `DATABASE_URL="$OWNER_DSN" python -m app.db.bootstrap_schema` as the owner, and run acceptance tests with `WORKFLO_TEST_POSTGRES_URL="$RUNTIME_DSN"` as the runtime role. Keep the owner DSN out of test/runtime steps and logs. It must fail—not skip—when PostgreSQL is unavailable or when the PostgreSQL test selection reports any skipped test; make the new PostgreSQL test module fail at collection/setup if its DSN is missing, and assert the expected JUnit skip count is zero. The upgrade fixture must create a genuine pre-migration schema/data set rather than using the new model's `create_all` as a substitute. No cloud or paid service is needed.

Required assertions include:

- Legacy refresh rejection through both route prefixes for bare PBKDF2 and `wfenc1:` rows, while the matching pre-cutover access tokens retain their existing validity until expiry or prior pair revocation.
- Both cross-prefix issuance/refresh/revoke directions and route-specific success/error wire formats.
- Indexed query plans / SQL capture proving new-format access and refresh lookup uses the digest index and does not fall back to table-wide verifier loops.
- HMAC domain separation, wrong token, unknown digest, wrong key version, missing/invalid production config, key-rotation overlap, refusal to retire a key while any unexpired access/refresh record (including a consumed refresh token needed for replay detection) references it, and successful retirement only after the unexpired-reference count reaches zero.
- Concurrent refresh and device-code exchange races, replay-triggered family revocation across multiple generations, and transaction failure injection before/after token consume and at commit.
- Migration fresh-database install, upgrade with historical bare-hash and `wfenc1:` rows, repeat application, checksum mismatch, interrupted application/recovery, rollback-forward behavior, and runtime-role privilege checks.
- New-format issuance with missing organization context or unavailable envelope/DEK fails closed before persisting a token row or returning credentials.
- Secret-canary tests proving no raw token, HMAC lookup secret, KEK, or JWT secret reaches logs, traces, audit events, test output, or evidence.

CI must include the control-plane PostgreSQL workflow on any change under `apps/control-plane/**` and must provision PostgreSQL for this task. A passing monorepo/Cortex backend job, SQLite unit suite, architecture scan, or documentation-only workflow is not a substitute for these tests.

### 7.5 Evidence packet and completion definition

Commit the following under `docs/pilot/evidence/CP001-A/`:

- `REPORT.md`: base/head SHAs, exact changed paths, design decisions, migration id/version/checksum, cutover dry-run counts, reviewer findings, and final status.
- `commands.log`: exact commands, working directories, environment class, exit codes, and unfiltered pass/fail/skip totals.
- `results/`: JUnit XML and bounded PostgreSQL role/migration/concurrency diagnostics.
- `SHA256SUMS`: hashes for every committed evidence artifact.

CP001-A completion requires every checkbox in §§4–5 to be evidenced, full control-plane tests green, real PostgreSQL tests green with zero skips, a clean self-review/secret scan, independent GPT-6 review, and the human/security approval required for this Tier-3 change. A code commit, local SQLite pass, docs PR, or green unrelated CI job is not completion.

## 8. Handoff and sequencing

- **CP001-A:** implement this contract, run the complete acceptance matrix, and obtain independent plus human/security review.
- **CP001-B:** only after CP001-A acceptance, migrate the Go CLI to `/v1/auth/*` and verify device flow, refresh, logout, and revocation. Keep `/oauth/*` compatibility routes live.
- **CP001-C:** any future route-retirement discussion is separate and deferred until consumer inventory and measured usage evidence exist. This contract grants no retirement authority.
