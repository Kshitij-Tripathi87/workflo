# Workflo Phase 2 — Customer Runner, Strict Dispatch and Real KVM Plan

**Parent milestone:** CLI-to-control-plane stabilization and freeze  
**Target window:** 11–24 December 2026 (14 calendar days in the current pilot schedule)  
**Scope:** one customer-owned Linux x86_64 KVM runner, one Python/pytest profile, one fresh Firecracker microVM per attempt, one signed receipt and independent offline verification  
**Status:** PLANNED — runner work is not started; KVM host and trust-anchor prerequisites are not yet evidenced  
**Authority:** ADR-0022, ADR-0024, M1 control-plane contract and M1 milestone acceptance specification

---

## 1. Entry criteria

Do not start strict dispatch until the CLI freeze gate passes:

- [ ] Native CLI authentication, submission and status retrieval work against the real control plane.
- [ ] Membership backfill has an approved owner mapping; ambiguous organizations have no active guessed owner.
- [ ] Migration upgrade and RLS tests pass under a non-owner, non-superuser, non-BYPASSRLS PostgreSQL role.
- [ ] API authorization-negative tests prove denied requests persist no run, attempt or outbox rows.
- [ ] Idempotency replay and concurrent duplicate requests create exactly one logical admission.
- [ ] V2 strict admission is proven not to call the legacy SandboxExecutor.
- [ ] V1 compatibility tests remain green.
- [ ] Test evidence identifies exact commit, commands, environment class and exit codes.

If the KVM host is unavailable, continue independent runner-protocol work but mark KVM-dependent acceptance BLOCKED. Never substitute mocks, Docker, bwrap or namespaces-only execution for real KVM evidence.

## 2. Target outcome

A user submits an immutable repository SHA through the native CLI. The control plane creates one durable Run, RunAttempt and DispatchOutbox intent. A separately authenticated customer runner enrolls, advertises capabilities, claims an eligible attempt with a signed expiring assignment, and renews its lease using a fencing token. The strict dispatcher sends work only to that runner adapter. The runner fetches the exact source revision using short-lived repository-scoped credentials, provisions a fresh Firecracker/KVM microVM, runs the pinned Python/pytest profile, collects bounded evidence, independently proves host-side teardown, and returns a signed receipt that a separate offline verifier accepts.

**Out of scope:** AI agents, browser exploration, generated tests, patching, dashboard expansion, model inference and multiple language profiles.

## 3. Architecture boundaries

| Component | Responsibility | Prohibited responsibility |
|---|---|---|
| Native Go CLI | User OAuth, project selection, submit/status/cancel, receipt download and offline verify | Runner credentials, GitHub installation tokens or signer key |
| FastAPI control plane | User authz, durable run/attempt/outbox, runner registry, claim/lease/fencing, status/events and receipt metadata | Execute customer source or assert a VM/teardown event without host evidence |
| Runner adapter | Machine identity, capability report, claim/heartbeat/events/complete/fail | Reuse human OAuth or V1 API key as machine identity |
| Source broker | Fetch exact repo/SHA with short-lived credentials and create immutable source snapshot/digest | Pass GitHub credential to guest or logs |
| Existing Python Firecracker host | Verify eligibility and pinned artifact bytes, create one fresh VM per attempt, enforce host controls and collect lifecycle evidence | Accept guest self-attestation as host truth |
| Guest | Run one approved profile using structured argv and emit bounded untrusted results | Access host credentials, signer, runner token or broad host filesystem/network |
| Signer | Sign only after host-side trust predicates pass | Sign solely from guest-reported success |
| Offline verifier | Verify signature, explicit trust anchor, receipt, bindings and evidence offline | Reach control plane or silently fetch missing trust material |

Preserve the existing Python host and guest as the behavioral reference. ADR-0024 calls for incremental Go runner migration, not a parallel host rewrite. First connect the control plane to the existing Python Firecracker host through a narrow typed adapter. Migrate the host to Go only after protocol parity and real KVM Gate B pass.

## 4. Identity, protocol and state invariants

Use the canonical schema package and M1 contract as the source of truth. Do not invent independent status, assignment, evidence or receipt fields in Go and Python.

Required entities, reusing existing models where possible:
- Runner: immutable identity, tenant/project or pool scope, enrollment state, public-key/certificate metadata, protocol version, capability snapshot, health, drain and revocation state.
- RunnerEnrollment: one-time token verifier hash, expiry, consumed timestamp, creator and target scope.
- RunnerCredential: fingerprint, issuance/expiry/rotation/revocation metadata; no plaintext long-lived token at rest.
- RunAttempt: run binding, attempt generation, state, assigned runner, lease expiry and fencing data.
- DispatchOutbox: durable delivery intent, attempt binding, retry state and deduplication identity.
- RunnerEvent: bounded typed event, monotonic per-attempt sequence and idempotency identity.
- ReceiptArtifact: immutable receipt bytes/digest, signer fingerprint, evidence manifest and verification state.

Principal separation:
- User principal: OAuth scopes plus current organization/project membership.
- Runner principal: machine identity with only enrollment/capability/claim/heartbeat/event/complete scope.
- API-key principal: legacy V1 unless an approved contract explicitly scopes it further.
- GitHub source principal: short-lived repository permission held only on the customer runner.

No principal can be substituted for another. Organization/project IDs are selectors, never proof of authorization.

### Versioned API surface — follow the M1 proposal exactly

The M1 contract marks these as proposed endpoints, not routes already present. Freeze schemas/OpenAPI and auth dependencies before implementation. Do not introduce alternate spellings or a parallel runner API.

| Endpoint | Principal | Required invariant |
|---|---|---|
| POST /v2/runners/enroll | One-time enrollment proof | Single-use, expiring proof bound to runner public key/certificate and selected pool/project scope |
| GET /v2/runners/me | Runner | Returns only caller's own identity, pool, eligibility and capability snapshot |
| POST /v2/runner/claims | Runner | Atomically claims one eligible queued attempt; returns signed assignment, lease and fencing token |
| POST /v2/attempts/{attempt_id}/heartbeat | Runner | Current unexpired lease and claim generation required |
| POST /v2/attempts/{attempt_id}/events | Runner | Typed bounded events; monotonic sequence and duplicate idempotency |
| POST /v2/attempts/{attempt_id}/complete | Runner | Current lease holder only; immutable terminal transition after evidence validation |
| POST /v2/attempts/{attempt_id}/fail | Runner | Classified infrastructure failure; retry creates a new attempt |
| POST /v2/runners/me/drain | Runner / authorized operator | Idempotently stops new claims |
| POST /v2/runners/me/revoke | Authorized operator | Revokes machine identity and immediately denies future claim/heartbeat/completion |
| GET /v2/runs/{run_id} | CLI user | User status is scoped to current authorized project; cross-tenant IDs return non-enumerating 404 |
| GET /v2/runs/{run_id}/receipt | CLI user | Receipt access is project-authorized; signed bytes are immutable |
| GET /v2/me and GET /v2/projects | CLI user | Use the M1 identity/project selection contract; do not invent client-side organization/project authority |

Every mutation carries correlation metadata and uses the stable M1 error envelope. Audit caller identity, tenant/project, run/attempt, policy version and outcome. Do not expose secrets, exception internals or unbounded guest-controlled strings.

Freeze wire enums against existing canonical schemas. The conceptual lifecycle is:

    Runner: UNENROLLED -> ENROLLED -> ACTIVE <-> DRAINING -> REVOKED
    Attempt: CREATED/QUEUED -> CLAIMED -> STARTING -> RUNNING -> COMPLETING -> terminal

Map these states to the existing canonical vocabulary rather than adding incompatible values ad hoc.

### Enrollment

- High-entropy, single-use, short-lived enrollment token.
- Store only its hash/verifier; display raw token once and never log it.
- Bind exchange to runner public key/certificate, tenant/pool scope, capabilities, protocol version and expiry.
- Reject expired, replayed, wrong-scope and consumed enrollment tokens.
- Rotate and revoke credentials; revoked runners cannot claim, heartbeat or complete.
- Never reuse a CLI user's access/refresh token as runner identity.

### Capability and eligibility

Capability report includes host OS/architecture/kernel, usable KVM, Firecracker/jailer version, approved guest image digests, protocol versions, reserved CPU/RAM/disk, network-enforcement implementation and health/drain/revocation state.

Capabilities are assertions until verified. Claim must compare them with configured trusted pins and host checks. Self-reported eligible=true is not proof. Missing KVM, unapproved image, missing network applier, unverifiable assignment or insufficient capacity means no strict claim.

### Atomic claim, lease and fencing

- Claim atomically reserves capacity and transitions exactly one eligible attempt.
- Use transactional locking or compare-and-set so concurrent claimers cannot receive the same attempt.
- Assignment is immutable, signed and binds organization, project, run, attempt, runner, repo, full commit SHA, source/profile/policy/runtime digests, resource/network limits, nonce, protocol version, claim generation and lease expiry.
- Every heartbeat/event/completion binds runner, attempt, claim generation/fencing value and monotonic sequence.
- Reject expired, revoked, terminal, stale-generation and cross-run messages.
- Duplicate events are idempotent; sequence regression and same sequence/different body are rejected.
- On lease expiry, fence the old worker before retry. Retry uses a new attempt and new VM identity; never reuse an uncertain VM.
- Cancellation stops lease renewal, requests bounded teardown and records infrastructure/trust outcome.

### Durable outbox and dispatcher

The API transaction commits Run + RunAttempt + DispatchOutbox atomically. Delivery may be at-least-once; idempotent attempt identity and fencing make retries safe.

- Dispatcher reads only committed outbox rows.
- It targets the strict runner adapter, not SandboxExecutor.
- Retry uses bounded backoff and preserves dispatch identity.
- API/dispatcher restart must not lose intent.
- Missing runner/capacity leaves the run queued/admitted with explicit reason or transitions according to the frozen infrastructure error contract. It never falls back to a dev runtime.
- A test spy must prove zero SandboxExecutor invocations for the V2 strict path.

## 5. Source and strict execution bridge

### Source acquisition
- Verify the admitted full commit object ID.
- Fetch using short-lived repository-scoped installation credentials.
- Enforce path traversal, symlink, submodule, LFS, file-count, total-byte and per-file policy.
- Produce a canonical source inventory/digest.
- Remove credentials before guest start; test that they are absent from guest environment, mounts, logs and evidence.
- Give the guest an immutable source snapshot, not a live host worktree mount.

### Host and artifact integrity
- Authorized Linux x86_64 host with usable KVM and configured Firecracker/jailer.
- Verify actual binary/kernel/rootfs bytes against trusted SHA-256 pins at point of use. Path equality or a configured digest-to-path map is not cryptographic verification.
- Reject symlink substitution, mutable/untrusted artifact directories, ownership/mode mismatch and digest mismatch.
- Address TOCTOU by verifying and using the same opened immutable object/file descriptor or a protected immutable artifact store.
- Enforce cgroup resource limits, seccomp, network namespace/egress policy, jailer boundary, read-only base image and fresh writable disk.
- No Docker, bwrap, host-process or namespaces-only fallback is allowed to satisfy strict acceptance.

### Guest protocol and deterministic profile
Use the existing typed host/guest protocol. Bind every message to run, attempt, sandbox, nonce, sequence and protocol version. Bound size, event count, runtime and output. Reject unknown operations, replay, stale and cross-attempt messages. Never interpolate repository-controlled values into a host shell command.

Run only the pinned Python/pytest profile:
- exact profile identifier/version and runtime digest;
- structured argv, no arbitrary host shell;
- bounded CPU/RAM/PID/disk/time/network/output;
- synthetic test accounts or approved disposable dependencies;
- structured result manifest and exit code;
- guest reports remain untrusted until correlated with host lifecycle evidence.

## 6. Teardown, receipt and outcome semantics

After execution, collect these eight independent host-side observations:
1. VMM process exited.
2. VM stopped.
3. cgroups removed.
4. network namespace/device/rules removed.
5. disk/workspace destroyed.
6. sockets/listeners closed.
7. capabilities expired or revoked.
8. process scope empty.

The canonical MicroVM teardown record must include all required observations. Missing, unknown, timed-out or failed checks prevent VERIFIED_CLEAN. The guest cannot claim its own teardown.

Keep three axes separate:
- Execution: did infrastructure run and terminate correctly?
- QA: did the pinned test profile pass or fail?
- Trust: were source, policy, runtime, evidence and teardown independently verified?

A failing pytest run can have trustworthy evidence. A passing pytest run with unknown teardown cannot have a clean-trust result.

The signer is outside the guest and signs only after host-side policy/evidence/teardown predicates pass. Its private key is unavailable to guest, source broker and workload processes. Offline verification works with networking disabled on a separate clean machine and validates explicit trust anchor, canonical receipt, repo/full SHA/source digest, run/attempt/runner/sandbox, profile/policy/runtime digests and evidence hashes.

## 7. Fourteen-day work sequence

| Day | Focus | Exit evidence |
|---:|---|---|
| 1 | Runner contract freeze | Canonical schemas/OpenAPI, principal/permission matrix, error envelope and state mapping reviewed |
| 2 | Enrollment and machine credential | Single-use token, hash-only storage, public-key binding, rotation/revoke tests |
| 3 | Capability registration and strict eligibility | Real capability probe, trusted pin comparison, non-KVM and missing-artifact rejection |
| 4 | Atomic claim and capacity | Concurrent claim test, one winner, no double assignment |
| 5 | Lease, heartbeat and fencing | Expiry, stale generation, duplicate/out-of-order events and revoked-runner negatives |
| 6 | Outbox-to-runner adapter and admission load | Restart/retry durability; spy proves no legacy executor call; exercise the M1 15-user / 45-run-submission profile |
| 7 | Recovery and cancellation | Cancel, crash, lease-expiry, drain/revoke and new-attempt behavior |
| 8 | Source broker and integrity | Exact SHA, credential removal, manifest digest and hostile source-layout tests |
| 9 | Firecracker host adapter | Pinned byte verification, KVM eligibility and fail-closed preflight |
| 10 | Real KVM boot and handshake | Fresh VM, attempt-bound authenticated vsock, negative host-access tests |
| 11 | Deterministic pytest and evidence | Bounded structured execution and source/runtime/policy/evidence binding |
| 12 | Teardown and signing | Host-observed teardown predicates; signer refuses incomplete record |
| 13 | Offline verifier and adversarial suite | Tampered receipt/evidence, wrong key, replay and offline tests |
| 14 | Clean-host rehearsal and sign-off | Full run, evidence packet, PASS/BLOCKED/NOT_RUN and owner review |

If KVM/trust anchor is unavailable on Day 1, complete Days 1–8 and independent software tests, but mark Days 9–14 externally blocked. Do not simulate acceptance.

## 8. Required test matrix

### Control plane
- User token cannot call runner endpoints.
- Runner cannot create user runs, browse arbitrary projects or claim another pool.
- Enrollment token is single-use, expires and is scope-bound.
- Revoked/draining/ineligible runner cannot claim.
- Two runners racing for one attempt yield one winner.
- Expired lease fences old worker; old generation cannot heartbeat/event/complete/fail.
- Duplicate event with same body is idempotent; same sequence/different body is rejected.
- Duplicate completion cannot mutate terminal attempt.
- Restart after DB commit redelivers durable outbox without duplicate run/attempt.
- Missing eligible runner does not invoke legacy executor.
- Capacity reservation cannot oversubscribe configured resources.
- The M1 15-user / 45-run-submission load profile produces no duplicate run, attempt or outbox rows, no cross-tenant disclosure and no unbounded queue/worker oversubscription.

### Host, guest and source
- No KVM, wrong architecture, wrong Firecracker/jailer, wrong kernel/rootfs or digest mismatch fails closed.
- Artifact path symlink/replacement/TOCTOU attempt is rejected.
- Partial network setup failure rolls back or quarantines host before reuse.
- Guest cannot read runner token, GitHub credential, signer key or host filesystem.
- Host API rejects unknown, oversized, cross-attempt, replayed and stale messages.
- Hostile source layout follows explicit file/path/submodule/LFS policy.
- Output/evidence limits hold under noisy output.
- One attempt always gets a fresh VM and writable disk.

### Teardown, receipt and offline
- Kill guest/VMM at each lifecycle stage and verify independent recovery.
- Every teardown check is independently falsifiable.
- Missing/unknown teardown evidence blocks clean trust and signing.
- Test failure with clean infrastructure keeps QA failed but can have verified trust.
- Passing tests with corrupted evidence or unknown teardown never become trusted success.
- Wrong key, modified receipt/evidence, wrong repo/SHA, policy/runtime mismatch and old-attempt replay fail offline.
- Verifier works with network disabled and explicit trust anchor.
- No private key, OAuth token, runner token or GitHub credential appears in logs/artifacts.

## 9. Exit gates

| Gate | Required result |
|---|---|
| R1 — Identity | Separate runner principal, one-time enrollment, rotation and revocation |
| R2 — Assignment | Signed immutable assignment and trusted verification before host action |
| R3 — Lease | Atomic claim, capacity reservation, heartbeat, fencing and recovery |
| R4 — Dispatch | Durable outbox bridge; strict route never calls SandboxExecutor |
| R5 — Source | Exact SHA/digest; source credentials removed before guest |
| R6 — KVM | Fresh Firecracker/KVM VM per attempt on authorized host, no fallback |
| R7 — Teardown | All host checks independently verified |
| R8 — Receipt | Host-side signer and independent offline verification |
| R9 — Security | Cross-tenant, protocol, replay, artifact, credential and network negatives pass |

R1–R5 failures are engineering blockers. Missing KVM, customer credentials or trust-anchor provisioning is external only for R6–R8; continue independent work. No unsigned assignment is accepted as a production path.

## 10. Change boundaries

- Do not widen membership/permission semantics; consume the frozen CLI/authz contract.
- Do not change V1 routes or receipt V5 semantics.
- Do not implement multi-agent orchestration, inference, browser QA, patch generation, dashboard, billing or multiple language profiles.
- Do not add a Go runner host until the Python adapter demonstrates protocol parity and real KVM fixture passes.
- Do not treat Docker/bwrap/namespace tests as KVM evidence.
- Every public endpoint gets OpenAPI fixtures, unit tests and tenant-negative integration tests.
- Every attempt transition is audited and guarded by transaction/state predicates.
- Keep runner credentials and signing keys outside the guest; redact secret-bearing errors.
- One production writer owns runner lifecycle code at a time; independent review focuses on assignment verification, fencing, host lifecycle and receipt trust.

## 11. Decisions required before implementation

Record:
1. canonical runner identity and credential method;
2. one-time enrollment scope/expiry and credential rotation;
3. trusted assignment signing format and trust-anchor source;
4. runner pool/project tenancy model;
5. claim lease duration, heartbeat interval and fencing generation;
6. atomic capacity reservation and crash-recovery policy;
7. source credential broker and GitHub permission model;
8. approved Firecracker/jailer/kernel/rootfs digests and artifact custody;
9. network egress/rollback and host quarantine behavior;
10. signer key custody, key ID/trust-anchor distribution and offline verifier trust model.

All decisions must align with existing contracts and ADRs. Any change to receipt/lifecycle/assignment semantics is separately versioned and reviewed.

## 12. Completion report

Report each gate as PASS, BLOCKED_EXTERNAL, BLOCKED_ENGINEERING or NOT_RUN. Include exact commit, runner/host fingerprint, artifact digests, commands/exit codes, test counts, evidence bundle hash, signer fingerprint and independent offline verifier output.

**Phase 2 is accepted only when a clean machine can submit, observe and independently verify a real Firecracker/KVM attempt.** A green unit suite or a receipt signed by a guest-facing key is not enough.
