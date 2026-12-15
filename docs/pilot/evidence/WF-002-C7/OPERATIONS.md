# C7 | Production qualification runbook

**Hold deployment.** This is an operator checklist for an authorized environment. No real endpoints or keys are included. The [C6 ingress contract](../WF-002-C6/BOUNDARY.md) still applies except where C7 makes a dependency mandatory.

## Provision and validate

1. Record the approved change, image digests, topology, recovery targets, incident commander, on-call route, reviewer and rollback decision maker. Keep production ingress closed until the operator signs off. Never copy test credentials or trust authentication from the rehearsal.
2. Use the production posture flags on the API and retain all previous guard requirements. Supply LOGIN_PROXY_PEERS as exact dashboard egress IPs, and provision a separate random LOGIN_PROXY_KEY_HEX through managed secrets. Disable automatic proxy header processing. Do not log requests, cookies, assertions, credentials, database URLs or decrypted session contents.
3. Every production API must use the same REDIS_URL and logical database. Require authenticated Redis, rediss with certificate and hostname validation outside loopback, restricted access, no eviction and tested persistence/failover. Confirm the quota script has the required permissions. A successful probe per process cannot establish that two URLs point to the same service. Prove it with the joint limit test below. Redis downtime must cause unavailable logins, never local fallback.
4. Keep the session database separate and use C6's session-store.sql under its owner. Restrict wf_dashboard to the session schema, required reads, inserts and deletes with no other role memberships. Provide WORKFLO_SESSION_DATABASE, WORKFLO_SESSION_KEY_HEX and the separate proxy key only to the appropriate services. Check key identifiers and secret-manager versions across replicas without copying values into evidence. A vacant table cannot prove that encryption keys match.
5. Build the dashboard and run npm start or npm run start:ingress. Never use a plain next start or WORKFLO_LOCAL_TEST for production. Both public and control origins require HTTPS. Validate certificates, DNS, source-preserving routing and client identity on the real network. Test an approved synthetic tenant from multiple external addresses. Record dashboard and API assignments. Across two APIs one address must admit five attempts and return 429 on the sixth within 300 seconds despite changing forwarding headers. Different users sharing a NAT intentionally share the IP allowance.
6. Before changing quota versions, drain authentication on all replicas for at least 300 seconds after the final attempt. C6 fixed counters and C7 sliding windows use separate keys. Do not mix versions or empty Redis to clear failures. Apply the same drain when quota history is lost or during rollback.

## Monitor and alert

Configure private executors with the same runtime environment and network access as their service. From apps/control-plane run `python -m app.qualification_probe`. From apps/dashboard run `node probe.mjs`. Both return JSON and exit 0 on readiness or 1 on error. Set an external timeout. The probes test backing services, not the public route. Probe actual HTTPS separately. The API /v1/health endpoint alone is liveness only.

Recommended initial thresholds for operator validation:

| Signal | Alert and response |
|---|---|
| Probe failure or timeout twice at 30-second intervals | Page on-call. Remove affected instances from admission and inspect the reported stage. |
| Incorrect quota, cross-tenant data, failed revocation, restoration of a revoked session or unverified execution presented as trusted | Immediately halt admission, isolate and preserve redacted evidence. Require incident review before resumption. |
| Redis eviction, clock drift near assertion tolerance, replication lag or KMS failure | Block rollout. Verify time sync and quota history before resuming. |
| Session utilization at 400 of 500 or greater for five minutes | Warn on-call. Check expiration, traffic and saturation. Do not raise the cap automatically. |
| Login failures, 429 and 503 rates, timeout latency, connection pool pressure and storage saturation | Monitor per instance and fleet. Compare with a representative baseline and investigate changes. |
| Missing backup, failed integrity check, stale restore rehearsal or failed alert delivery | Hold release until a tested recovery path and alert acknowledgement exist. |

Route events without identity labels or secrets. Rehearse the negative path in staging, confirm an actual notification and acknowledgement, then record recovery time. No alert destination was configured by this work.

## Recovery and rollback

Quiesce writes. Capture encrypted snapshots and WAL positions for both databases, configuration digests and key version references. Restore to isolated destinations without user ingress. Validate table contents, sequences, schema, grants, role ownership, forced RLS and key availability. Compare recorded recovery time and data loss with agreed targets. Exercise a second restore from off-host media. Never publish restored login handles or replay an old authorization snapshot into a live tenant.

Validate a synthetic account privately with the recovered key. Drain sessions, invalidate stale authentication families and clear restored handles before a cold session-key rotation. Distribute the new key atomically, verify old cookies are rejected and require fresh sign-in. The local harness demonstrates a cold rotation only. It does not rehearse KMS escrow, OAuth family invalidation or zero-downtime rotation.

On rollback freeze writes, isolate failing instances and retain audit evidence. Revert only to a separately approved compatible image and configuration after quota drain. Re-run both probes, tenant negatives, shared login limits, revoke and restore checks before staged traffic. C6 alone lacks the mandatory C7 gates. If no previously qualified version exists, keep ingress closed and fix forward. Never bypass production guards to restore availability.
