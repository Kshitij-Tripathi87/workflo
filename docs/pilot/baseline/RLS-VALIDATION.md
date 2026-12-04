# P1-05 — PostgreSQL Tenant-Isolation Validation

**Base:** `6391996` · **Evidence:** `docs/pilot/evidence/P1-baseline/rls/` · **Class:** LOCAL_INTEGRATION_TESTED (real PostgreSQL 16.16, local, ephemeral). Not independently approved.

## 1. Setup

| Item | Value |
|---|---|
| Server | PostgreSQL 16.16, `127.0.0.1:55432`, data in `/tmp/wf-pg` (ephemeral) |
| Owner role | `workflo_owner` — NOSUPERUSER, NOBYPASSRLS; owns DB, schema `public` and all tables |
| Runtime role | `workflo_runtime` — NOSUPERUSER, NOBYPASSRLS, not owner; DML grants only |
| Schema | `python -m app.db.bootstrap_schema` as owner (SQLAlchemy `create_all` + `db/rls/001_tenant_rls.sql`) |
| State verified | 7 tables `relrowsecurity=t`, `relforcerowsecurity=t`, owner `workflo_owner`; 9 policies (`db-state.txt`) |

## 2. Repository test result

`tests/test_postgres_rls_integration.py` with `WORKFLO_TEST_POSTGRES_URL` pointing at the runtime role: **FAILED** (`rls-test.log`).

- First failure: `assert db_check["rls_policies"] == 8` → actual 9. `verify_production_database()` passed (`status=verified`, `runtime_role=workflo_runtime`). The test predates `tenant_isolation_run_attempts` (commit `7bd925c`, 2026-11-12). **BL-03 — stale assertion.**
- **BL-01:** `rg WORKFLO_TEST_POSTGRES_URL .github scripts Makefile` → no matches. CI never provisions this test; it is always skipped (`185 passed, 1 skipped`). The docstring claim that CI "must run" it is false. This contradicts master plan rule 6 (no silently skipped mandatory gates).

## 3. Diagnostic run (temporary copy, not committed)

A temporary copy with only the stale count changed (`diagnostic.diff`) was run and deleted. It **FAILED** at `ApiKeyService.create_key` → `await self.db.refresh(record)`: `InvalidRequestError: Could not refresh instance`.

**BL-02 root cause (source-confirmed):** `create_key` calls `set_tenant_context()` (transaction-local `set_config(..., true)`), inserts, then `commit()` — which clears the GUC — then `refresh()` re-selects the row in a new transaction with no tenant context. FORCE RLS correctly hides it. Effect: API-key creation fails on a production-configured database. The database behaves fail-closed (no leak), but a core write path is broken and the remaining assertions of the test (auth lookup, cross-tenant invisibility through the service layer) could not be exercised. Other services may share the commit-then-read pattern; audit required.

## 4. Direct SQL isolation probe (as `workflo_runtime`)

Scripts and outputs: `sql-isolation-probe.sql/.log`, `sql-isolation-probe-2.sql/.log`. (The first script's tenant-B insert failed on my fixture's duplicate `key_hash`; the second script corrects it.)

| # | Check | Expected | Observed |
|---|---|---|---|
| T1/T2 | No tenant context: `projects`, `api_keys` | 0 rows | 0, 0 ✔ |
| T3 | Context `proj-a` | only A rows | `proj-a`, `key-a` ✔ |
| T3c | Context `proj-b` | only B rows | `proj-b`, `key-b` ✔ |
| T4 | A inserts key for B | RLS violation | `new row violates row-level security policy` ✔ |
| T5b | A updates/deletes B rows | 0 affected | `UPDATE 0`, `DELETE 0` ✔ |
| T6 | A moves own key to B | RLS violation | violation ✔ |
| T7 | Context after COMMIT | reset → 0 rows | 0 ✔ |
| T9 | Runtime disables RLS | denied | `must be owner of table api_keys` ✔ |
| T8 | Session sets `app.api_key_lookup=on` | all keys visible (by design) | all keys visible — **note** |
| T10 | Tables without RLS | — | `organizations`, `org_data_keys`, `users`, `oauth_tokens`, `devices`, `device_codes`, `provisioned_keys`, `dispatch_outbox` readable without context |

## 5. Conclusions

- Database-level tenant isolation for the 7 RLS tables **holds** under a non-owner, non-BYPASSRLS role (LOCAL_INTEGRATION_TESTED).
- **BL-04 (Medium):** 8 tables have no RLS. `org_data_keys` holds wrapped data keys and `oauth_tokens` holds token hashes; both rely solely on application-layer scoping. Decide per table: add RLS, or document as internal-only with application-layer tests.
- **T8 note (Low, defense-in-depth):** the API-key lookup GUC is settable by any runtime session, so under SQL injection it would expose all key hashes (envelope-sealed). Acceptable only if documented; consider a SECURITY DEFINER lookup function instead.
- Required fixes (post-C1 task contracts): BL-02 code fix; BL-03 test update; BL-01 add PostgreSQL service + DSN to `control-plane.yml` making the test mandatory (non-skipping).
