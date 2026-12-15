# WF-002-C6 | Login capacity and session isolation

12 December 2026 · LOCAL_INTEGRATION · **No-go for deployment or release**

[Draft #128](https://github.com/Kshitij-Tripathi87/workflo/pull/128) stays on pilot/release-002-c, stacked on B. Worktree wf002c. [Work order](ORDER.md) · [Boundary and operator constraints](BOUNDARY.md) · [Changed paths](paths.txt).

| Revision | SHA |
|---|---|
| Frozen C | d9fa8e60a07e231c2873ef62ffea38db5329fd05 |
| Control plane, ingress, store and harness | 297f83bd2f06cb43c6dfc20fd6e2848fca08c11e |
| Final dashboard and browser test | b0b6bf95b307c699d5d41a94f632256f8a530999 |

All five GitHub Actions runs on the ingress implementation passed. The last implementation commit changes the dashboard and its browser test only. The evidence commit adds this packet. [Commands](commands.log) record reproduction details. Test execution preceded publication of the matching Git trees. No human approval is implied.

## Results

| Check | Exit | Passed | Failed | Skipped |
|---|---:|---:|---:|---:|
| Focused attribution and rate-limit tests | 0 | 10 | 0 | 0 |
| Control plane, including focused suite | 0 | 248 | 0 | 0 |
| Dashboard lint, strict TypeScript, optimized build | 0 each | 3 | 0 | 0 |
| Capacity and browser scenario | 0 | 14 checkpoints | 0 | 0 |

[JUnit](junit.xml) with hostname redacted. [Capacity log](capacity.txt). Linux x86_64, Python 3.12.16, pytest 9.2.0, FastAPI 0.141.1, asyncpg 0.32.0, SQLAlchemy 2.1.10, PostgreSQL 16.2, Node 24.24.0, Next 16.4.6, postgres.js 3.4.7, Playwright 1.62.0, Chromium 158.0.8127.0. Control database wfc used wf_owner for bootstrap and workflo_runtime for requests with RLS enabled. Neither is a superuser or has BYPASSRLS. Migrations and RLS policies are unchanged from [C](../WF-RELEASE-002-C/postgres.txt). Separate wf_sessions database used the restricted wf_dashboard login. Only the failure-injection test used the owner to corrupt a synthetic record and temporarily revoke SELECT.

- Twelve users signed in concurrently from twelve distinct TCP source addresses with no login retry. Each account was verified through a second dashboard process.
- Six simultaneous valid attempts from one address split across both processes returned five successes and one 429. Forged forwarding fields and fake dashboard attribution did not increase the allowance. Focused tests cover stale, future, altered, duplicate, untrusted and missing assertions, malformed config and IPv4-mapped IPv6.
- One dashboard restarted and read a previous session. Revoking there invalidated the old handle on its peer. The 500-slot test filled unused slots with synthetic rows. It demonstrates the bound, not 500 live users.
- Tampered ciphertext and revoked database privileges failed closed. Unconfirmed logout cleared the cookie when the server could respond. During an offline logout, both open browser tabs hid the account and warned that revocation was unconfirmed.
- A temporary local certificate validated the HTTPS listener and Secure, HttpOnly, SameSite=Strict host cookie. Browser and control-plane traffic otherwise used isolated loopback. No operator secrets or production services were accessed.

## Review and release limits

The read-only AI reviewer found proxy processing in the launchers, overly broad forwarding, missing cleanup after storage failures and uncertain logout handling. Recheck at 297f83bd2f06cb43c6dfc20fd6e2848fca08c11e found all four addressed and raised the offline-tab follow-up, fixed and browser-tested in the next commit. Independent human security approval is still pending.

Early harness startup failed once before Uvicorn was ready. The harness now waits for listener readiness before invoking the test. A development run exposed a SQLite cleanup thread warning that did not recur in the final PostgreSQL-enabled suite. Four existing collection and dependency warnings remained. npm proxy configuration and Tailwind module-type warnings were nonfatal.

This evidence covers two dashboard processes sharing one isolated session database, one control-plane process and one local host. The API ran with lifespan disabled for testing. No packaged container or production topology was started. Multi-control-plane limits, sustained traffic, physical network attribution, production TLS, backup and key recovery, monitoring, rollback and human review remain open. An HTTP proxy or NAT that hides source addresses still shares a quota. Real KVM host and administrator authorization, teardown, signing and offline receipt qualification remain blocked. No merge, deployment or release.
