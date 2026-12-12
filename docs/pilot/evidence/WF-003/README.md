# WF-003 | External qualification handoff

**BLOCKED · NO-GO · 13 December 2026**
Both required owners await explicit approval and participation confirmation. The repository owner may coordinate and provide evidence. Repository ownership confers neither role. No invitations, assignments, environment changes or release actions are authorized.

| Responsibility | Approved person | Authority reference | Participation confirmed | First deliverable |
|---|---|---|---|---|
| Independent human security reviewer | Pending | Pending | Pending | Independence declaration and review scope covering all four PRs |
| Infrastructure administrator | Pending | Pending | Pending | Approved environment boundary, topology and authorized test window |

The coordinator records dated approvals and separate confirmations in the [gate record](GATES.md). Only then can WF-003 start. Review and topology planning can proceed in parallel. Infrastructure approval alone does not grant KVM access, production access, fault injection, key changes or deployment rights. Record separate permissions for each exercise.

## Frozen review target

Review the [combined change](https://github.com/Kshitij-Tripathi87/workflo/compare/7fab4af59ede328a20a60960d9d367694ac196af...8516b49f07d63520d83b3d3f443149a519bdd613) from `7fab4af59ede328a20a60960d9d367694ac196af` through C7. The last PR alone omits earlier trust boundaries. The combined diff covers 109 files. Use the [path inventory](paths.txt) to allocate coverage.

| Layer | Frozen head | Starting evidence |
|---|---|---|
| [#126](https://github.com/Kshitij-Tripathi87/workflo/pull/126) A | `5c1481e304073ddcb5356ad1e2f3b1f9c3507239` | [Identity and grants](../../WF-RELEASE-002-A.md) |
| [#127](https://github.com/Kshitij-Tripathi87/workflo/pull/127) B | `71ae098b5c5c1985d6aa40b328996db9813322c4` | [Dispatch](../WF-RELEASE-002-B/REPORT.md) |
| [#128](https://github.com/Kshitij-Tripathi87/workflo/pull/128) C including C6 | `1234b6660d86b2c703ff6c190c10058fc0d364fa` | [Workspace](../WF-RELEASE-002-C/REPORT.md) · [Attribution and sessions](../WF-002-C6/REPORT.md) |
| [#129](https://github.com/Kshitij-Tripathi87/workflo/pull/129) C7 | `8516b49f07d63520d83b3d3f443149a519bdd613` | [Local qualification](../WF-002-C7/REPORT.md) · [Runbook](../WF-002-C7/OPERATIONS.md) |

GitHub snapshot on 13 December IST showed all four open, draft and unmerged, each based on the preceding head after A. Each had zero submitted reviews and zero inline threads. C7 Dashboard CI, Native CLI and Control Plane CI succeeded. The implementation exercised locally was `7b680858218b296422a94f16da3c67f1de834448`. C7 added the report afterward. Recheck every head, base, image and configuration digest before testing. If any changes, suspend sign-off, document the delta and repeat affected tests against the new revision.

## 1 · Independent review

The reviewer traces one synthetic tenant from account through project grant, policy, admission, lease, cancellation and evidence access. Repeat with a second tenant and revoked privileges. Record the authenticated principal, expected decision, actual status, visible state changes and audit result using synthetic identifiers only.

| Boundary | Required observations |
|---|---|
| Identity and PostgreSQL | Exercise all five roles and cross-tenant reads and writes under the actual non-owner runtime role. Verify RLS, missing tenant context, pooled connection reuse, revoked membership and grants. Check existing-account UUID invitations expire after 48 hours, are single-use and recheck issuer authority. |
| Authorization | Only Developer submits runs. Only Owner and Admin manage dispatch policy. Lead's reserved permission grants no dispatch rights. Compare UI with server enforcement including stale tabs and organization changes. |
| Dispatch | Verify atomic run, attempt and outbox writes including rollback. Admit 50 simultaneous distinct submissions without retries. Match replay to original run and reject changed payload with 409. Verify exclusive claims, 60-second leases, 15-second heartbeats, increasing generations and fresh attempts only on transient retry. |
| Runner trust | Check Ed25519 request binding, expiry, replay rejection and revocation. Stale owners cannot heartbeat, write events or artifacts, or complete. Cancellation stays pending through host termination and teardown. Keep QA, execution and trust outcomes independent. |
| Authentication | Review [attribution](../WF-002-C6/BOUNDARY.md), exact peers, assertion binding and clock limits, hostile origins, encrypted sessions, hashed handles, Redis atomicity, service identities, log redaction and separation of signing, assertion and session keys. Cross-check the operator traces below. |

Deliver a signed report covering the combined SHA, exclusions, findings and retests. Critical or high findings and any broken invariant stop qualification. Record a disposition for every other finding. Only the single authorized implementation writer may remediate in a separate reviewed change. The independent reviewer confirms closure.

## 2 · Infrastructure and network

The administrator supplies an as-built diagram, listener and firewall inventory, service identities, certificate chain and expiry evidence, sanitized configuration digests, key version references and clock offsets. This diagram is the proposed path to validate.

```mermaid
flowchart TD
  U[Approved synthetic clients] --> L[Source preserving load balancer]
  L --> D[Two TLS dashboard listeners]
  D --> S[(Dedicated session database)]
  D --> A[Two TLS control plane instances]
  A --> P[(Control PostgreSQL with RLS)]
  A --> R[(Shared authenticated Redis)]
```

1. Follow the [C7 runbook](../WF-002-C7/OPERATIONS.md) with normal lifespan, private probes and external HTTPS checks. Verify all launch paths, trusted egress, restricted direct access, TLS hostname and chain validation, managed keys, database grants, Redis persistence and no eviction. Missing or invalid prerequisites must prevent service admission. Record failed and successful probes per instance.
2. Use approved synthetic clients through the actual ingress. Capture redacted per-request timestamps and both replica assignments. Vary forwarding headers and IPv4-mapped forms. One canonical address gets exactly five admissions across both APIs and a sixth 429. Confirm rejection before the oldest admission expires and renewed admission after a full 300 seconds using real elapsed time. Verify independent quotas for distinct addresses and shared limits behind NAT.
3. In an authorized isolated environment test Redis interruption, failover and recovery. Login must fail closed during loss of quota enforcement. Verify retained history or drain all login traffic for 300 seconds after the last attempt. Never mix quota versions. Test session-store outage, explicitly unconfirmed logout, restart continuity, modified ciphertext rejection and confirmed revocation across replicas.
4. Race admissions at the 500-session global bound and verify expiry within 15 minutes. Separately agree workload, duration, latency and error budgets before testing capacity. Report measured concurrency, p95 and p99 latency, errors and saturation. The session cap supplies no throughput guarantee.

## 3 · Recovery and operations

Before the drill agree RPO, RTO, alert acknowledgement target and rollback authority. Use approved isolated destinations. Recover both databases from encrypted off-host backups and perform point-in-time recovery to a recorded marker. Validate digests, sequences, grants, RLS and negative tenant access. Recover managed keys through the authorized custody process, test rotation and ensure revoked sessions stay invalid.

Measure data loss from the last durable restored marker to interruption and elapsed recovery from interruption to verified service readiness. Both must meet approved targets. Capture actual alert delivery, acknowledgement and clearance. Rehearse rollback to an approved compatible image with the quota drain and repeat security checks. If no qualified rollback exists, keep ingress closed. Obtain signed operator results, including deviations.

## 4 · Real execution

Require a separately authorized [Linux x86_64 KVM host and administrator](../../KVM-TEST-HOST-REQUIREMENTS.md). Bind host identity, runner enrollment, guest image, source commit and policy digests to each run. Exercise real checks in fresh Firecracker guests for success, failure, timeout and cancellation. Record isolation results and independently observed host termination and resource cleanup for every attempt. Missing teardown blocks trust. No simulator or container substitutes qualify.

## 5 · Receipts and decision

After gate 4, bind the result, artifacts, attempt generation and teardown evidence to a receipt signed under approved isolated custody. A separate verifier uses an independently provisioned trust root offline. Record verifier version, receipt digest and exit codes. Require acceptance of the original and rejection of modified artifacts, wrong source, missing teardown, substituted keys and invalid signatures. Preserve redacted signed findings and evidence references.

All five gates need signed evidence. A missing owner, omitted required case, unresolved blocker or unverifiable artifact keeps NO-GO. Only after closure may a candidate be prepared and separate merge and deployment authorization requested.
