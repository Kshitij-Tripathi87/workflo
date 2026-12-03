# P1-09 — Security Spot-Check (read-only source review)

**Base:** `6391996` · **Method:** targeted source reading; no exploit attempts; no product changes. · **Status:** findings are PROPOSED severities pending independent review (ChatGPT GPT-6) and owner disposition. Not a security approval.

| ID | Severity | Area | Finding | Evidence |
|---|---|---|---|---|
| SEC-01 | **High** | OAuth refresh (DoS) | Both refresh paths load **every** `OAuthToken` row and run PBKDF2-SHA256 (100,000 iterations, random salt) per row until a match. Unauthenticated `/oauth/token` and `/v1/auth/token/refresh` therefore cost O(N tokens × 100k iterations) CPU per request; `oauth_tokens` has no tenant filter or index-based lookup. A modest token count plus repeated invalid requests can exhaust the API | `app/api/oauth.py:242-250`; `app/api/v1/auth.py:452-462`; `app/core/crypto.py:55-59` |
| SEC-02 | Medium | Token storage consistency | `/oauth/*` stores `hash_token()` output **unsealed**, while `/v1/auth/*` seals the same hashes with the org DEK (`envelope.protect`). Mixed representations; `/v1/auth` refresh calls `envelope.reveal` on rows that `/oauth` wrote unsealed. Confirms the historical finding "OAuth-path tokens bypass envelope sealing" is still open | `app/api/oauth.py:212-213` vs `app/api/v1/auth.py:411-412,538-539` |
| SEC-03 | Medium | Refresh replay | Presenting a revoked refresh token returns `invalid_grant` but does not revoke the rest of the token family (no reuse detection) | `app/api/oauth.py` refresh handler (`revoked_at` check) |
| SEC-04 | Medium | Tenancy coverage | 8 tables without RLS, incl. `org_data_keys`, `oauth_tokens`, `users`, `organizations` | `RLS-VALIDATION.md` §4 |
| SEC-05 | Medium | Production detection | All startup guards (JWT strength, RLS, KEK, dispatcher, idempotency) apply only when `ENVIRONMENT` is in `PRODUCTION_ENVIRONMENTS`; a mis-set environment silently runs with development defaults (SQLite, RLS off). Recommend fail-closed default or explicit `WORKFLO_DEV_MODE=1` opt-in | `app/core/startup_guards.py:43-48,51+` |
| SEC-06 | Medium | Inference privacy | Python CLI LLM config defaults to `mode="direct"` (model endpoint, bypassing the gateway). `apps/worker-engine/.../model/cloud_llm.py` direct client remains in tree (no importers found). Out of pilot scope but must be closed before any AI feature (master plan P11.3) | `apps/workflo-cli/src/workflo_cli/llm_config.py:48,135` |
| SEC-07 | Medium | Assignment authenticity | Strict signed-assignment mode rejects all signatures (no trusted verifier), and artifact pinning is path-based, not cryptographic (already self-reported in PILOT-006) | `docs/pilot/DECISIONS-AND-STATUS.md` PILOT-006 |
| SEC-08 | Low | API-key lookup GUC | Session-settable `app.api_key_lookup` exposes all key rows to SELECT | `RLS-VALIDATION.md` T8 |
| SEC-09 | Info (OK) | Demo token | `/v1/auth/demo-token` returns 404 in production and requires `ENABLE_DEMO_TOKEN=true` elsewhere | `app/api/v1/auth.py:236-246` |
| SEC-10 | Info (OK) | Voice provider keys | Stored with `envelope.protect_for_project`; status API returns metadata only | `app/api/v1/voice.py:153-189` |
| SEC-11 | Info (OK) | DB role guard | `verify_production_database()` rejects SUPERUSER/BYPASSRLS roles and table ownership by the runtime role; verified working on real PostgreSQL | `RLS-VALIDATION.md` §2 |

Recommended next steps (after C1): SEC-01 indexed token lookup (e.g. store a keyed HMAC lookup ID alongside the slow hash), SEC-02 single sealed representation with migration, SEC-03 family revocation, SEC-05 fail-closed environment default. All are Tier 3 (owner approval before, independent review after).
