# WF-002-C7 | Release qualification

**NO-GO for a controlled production pilot and full release.** Local configuration, quota and recovery checks passed. The production environment and independent human approvals remain outstanding.

[Draft PR #129](https://github.com/Kshitij-Tripathi87/workflo/pull/129) · pilot/release-002-c7 · worktree wf007 · LOCAL_INTEGRATION

| Source | Commit |
|---|---|
| Frozen C6, #128 | 1234b6660d86b2c703ff6c190c10058fc0d364fa |
| C7 implementation and harness | 7b680858218b296422a94f16da3c67f1de834448 |

[Exact change list](paths.txt) · [Commands](commands.log) · [Operations and rollback](OPERATIONS.md) · [Integrity manifest](SHA256SUMS)

## Evidence

| Local check | Exit | Passed | Failed | Skipped |
|---|---:|---:|---:|---:|
| Focused login and startup tests | 0 | 44 | 0 | 0 |
| [Control plane, including focused cases](junit.xml) | 0 | 262 | 0 | 0 |
| [Dashboard configuration tests](dashboard.txt) | 0 | 13 | 0 | 0 |
| Lint, strict type check and Next production build | 0 each | 3 | 0 | 0 |
| [Two-API qualification](replicas.txt) | 0 | 13 checkpoints | 0 | 0 |
| [C6 integration and browser regression](browser.txt) | 0 | 14 checkpoints | 0 | 0 |

The dashboard and control-plane checks ran against the implementation worktree. The commit includes the same tested components. Later changes in this packet are documentation only. Environment was Linux x86_64, Python 3.12.16, pytest 9.2.0, PostgreSQL 16.2, asyncpg 0.32.0, Redis server 6.2.14 from redislite, redis-py 8.2.0, Node 24.24.0, Next 16.4.6 and Chromium 158.0.8127.0. The Redis binary was a real server process used for local qualification only. No production credentials were used.

### What passed

- Two production-mode Uvicorn processes ran the full startup lifecycle with TLS and proxy rewriting disabled. Two direct TLS dashboard listeners used a shared encrypted session database. Each dashboard targeted a different API. The dashboard and API verified temporary local certificates. No external ingress was used.
- All 12 synchronized synthetic logins from different loopback addresses succeeded. The opposite replica returned the correct identity for each. Six concurrent requests from one address with varying forged headers returned five 200s and one 429. The new Redis script uses Redis time and a rolling 300-second window. A complete 300-second wall-clock expiry trial was not run.
- Every production API requires Redis. This avoids silently falling back to per-process memory when replica count is unknown. Startup exercises an independent temporary quota key. Stopping Redis returned HTTP 503 on login, made the private probe report quota failure and prevented a new API from starting.
- Dashboard startup refused an elevated member role, an unrelated database and a wrong encryption key against populated sessions. Remote Redis configuration explicitly requires hostname and certificate checks. Redis and PostgreSQL in this local rehearsal used private loopback, without remote TLS qualification.
- PostgreSQL bootstrap used wf_owner. workflo_runtime was the non-owner API login with RLS enabled. wf_dashboard used a separate database and restricted grants. All three roles were NOSUPERUSER NOBYPASSRLS. Existing [migration and RLS inventory](../WF-RELEASE-002-C/postgres.txt) is unchanged. Only the isolated fixture administrator performed backups, role provisioning and fault injection.
- After quiescing writes, the harness restored custom-format dumps into different databases. Sorted JSON row digests for every user table and recorded sequence values matched across 25 control tables and one session table. Restored identity lookup succeeded with the original ephemeral key. Clearing restored handles and switching keys rejected the old cookie and permitted fresh authentication. This is a cold rotation rehearsal. No assertion of byte equivalence, KMS recovery or point-in-time recovery is made.

### Findings and limits

A separate AI reviewer identified missing inherited-role denial, explicit remote Redis TLS verification and Redis process ownership checks. The reviewer rechecked those changes at the implementation SHA and found all three addressed. This was a static review. Independent human review of the stack is still required.

The first local rehearsal did not find user-installed SQLAlchemy after isolating HOME. The harness now sets the user package base explicitly. The final suite emitted five warnings, including an aiosqlite worker callback after event-loop closure. This test cleanup warning remains unresolved. Other warnings came from dependencies, test collection and parametrization. The build also reported the existing proxy and Tailwind module-type notices. JUnit hostname is redacted.

### Blocked or not run

Production routing, actual certificate and secret provisioning, Redis persistence and failover, operator alert delivery, external backup recovery, approved RPO/RTO, live rollback, signed release provenance and human security sign-off are **NOT RUN**. The new quota key must be introduced under the drain procedure. An approved x86_64 Linux host and administrator are still missing, so real KVM execution, teardown and trusted receipt qualification are **BLOCKED**. No merges, staging or production deployments, or release publication.
