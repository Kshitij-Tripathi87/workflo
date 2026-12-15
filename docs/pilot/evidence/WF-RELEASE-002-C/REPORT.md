# WF-002-C | Shared dashboard integration

12 December 2026 · LOCAL_INTEGRATION · [Draft #128](https://github.com/Kshitij-Tripathi87/workflo/pull/128)

| Reference | Commit |
|---|---|
| Frozen B | 71ae098b5c5c1985d6aa40b328996db9813322c4 |
| C0 | 29bf7bcda9abe013381069e4747d41ca7eca2c95 |
| Backend and dashboard integration | 2eb0935129202bf7560460a7e665d9db20dca880 |
| Final dashboard and browser tests | f260c7a2fa3c0e453d30e900b03e817b6b581862 |

Worktree wf002c on pilot/release-002-c. [Paths](paths.txt) through the tested commit. This packet adds documentation only. [Commands](commands.log) record the exact invocations. Linux x86_64, Python 3.12.16, FastAPI 0.141.1, SQLAlchemy 2.1.10, asyncpg 0.32.0, pytest 9.2.0, PostgreSQL 16.2, Node 24.24.0, Next 16.4.6, TypeScript 5.9.3, Playwright 1.62.0 and Chromium 158.0.8127.0.

| Final checks | Exit | Passed | Failed | Skipped |
|---|---:|---:|---:|---:|
| Control plane including A/B regression and two new PostgreSQL tests | 0 | 245 | 0 | 0 |
| Dashboard lint, strict type check, optimized build | 0 each | 3 | 0 | 0 |
| Chromium scenario, seven checkpoints | 0 | 1 | 0 | 0 |
| Ruff and Git whitespace check | 0 each | 2 | 0 | 0 |

[JUnit](junit.xml) has the host name redacted. [PostgreSQL inventory](postgres.txt) lists migrations, role flags and RLS policies. Runtime workflo_runtime used transaction-local workspace actor, organization and dispatch project settings after permission checks. Only wf_owner bootstrapped the schema. No schema or rights changes. All five roles exercised. Explicit grant and removal, outsider denial, pagination, invalid UUID, cancellation, expired invitations, policy and run permissions tested. The service retains the 48-hour invitation default.

[Browser results](browser.txt) used a built dashboard with loopback HTTP, real API and disposable PostgreSQL. Two synthetic accounts and a second owner tab exercised inbox acceptance, assignment, policy pinning, submission, timeline, delayed history, mobile width at 390px, authorization, audit, account context and logout. A real response was delayed until an organization change. Revocation returned 200 and both tabs returned to login. Cookie removal simulated session loss. Natural 15-minute expiry was not timed. All seven page paths returned 200, including the three C0 failures. Admission conveys no execution or trust.

## Findings and review status

The independent read-only AI review identified stale tab/account writes, delayed submission navigation and shared login throttling. The first two now have session context checks, tab notifications and mounted-view checks. The delayed-history test covers read races. Delayed submission navigation has no separate automated case. Human identity and RLS review remains pending.

**Multi-user beta remains blocked.** The existing API counts five login attempts per source IP per 300 seconds. A single dashboard server shares that limit across users. No spoofable client header is forwarded and the limit remains intact. A reviewed ingress arrangement and a multi-user login test are needed. Session handles live in one bounded Next process. Restart invalidates those sessions. Multi-replica operation, TLS deployment, upstream rate attribution and sustained load are unproven.

Set WORKFLO_DASHBOARD_ORIGIN and WORKFLO_CONTROL_ORIGIN to exact origins without trailing slashes. Use HTTPS outside loopback. Cookies are HttpOnly and SameSite Strict, with Secure and the __Host- prefix on HTTPS. Credential storage is server-side only. The legacy Voice page keeps its separate API-key flow. Local Uvicorn lifespan was disabled for the isolated browser harness. No actual production startup, live secrets, AI agents, customer checks, KVM, signing, new desktop build, merge or deployment.

Earlier development runs exposed test setup errors (proxy dependency, missing ephemeral envelope configuration, selector and browser context setup), a logout race and an incorrect expiry notice after normal logout. These attempts failed and are excluded from final passing totals. The corrected flow explicitly checks revocation, cookie removal, second-tab invalidation and absence of a workspace alert. Pytest reported four pre-existing dependency and collection warnings. npm warned about its environment proxy option.
