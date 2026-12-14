# Workflo Master Test Case Catalogue
**Document ID:** WF-TEST-CATALOG-001  
**Version:** 1.0  
**Planning baseline:** 14 December 2026  
**Code baseline inspected:** 5d40f7cc3b822db8101bf6d0ffa3d100ef0433bb  
**Status:** Required test specification. Test IDs below are acceptance requirements; they are not claims that the tests already exist or have passed.  
**Companion documents:** WORKFLO-PRODUCT-SPEC-V1.md, WORKFLO-IMPLEMENTATION-PLAN-V2.md, WORKFLO-TEST-EXECUTION-RUNBOOK.md

---

## 0. How to use this catalogue

Every case has:
- **ID:** permanent traceability key. Do not recycle IDs.
- **Setup/action:** minimum fixture and operation needed.
- **Expected oracle:** observable state, API response, durable row, artifact or denial that proves the result.
- **Level:** UNIT, CONTRACT, SERVICE, PLATFORM, ADVERSARIAL, END_TO_END or RELEASE.

The cases are target acceptance requirements. Existing tests may already cover them; map existing test functions to IDs during P0. If there is no matching test, create it. A test name, CI badge or old evidence report is not enough to mark a case passed: execute the mapped test against the exact commit and required environment.

### 0.1 Result states

| State | Meaning | Counts toward a gate? |
|---|---|---|
| PASS | Test executed and oracle satisfied | Yes |
| FAIL | Test executed and oracle failed | No |
| BLOCKED | Test could not run because a named external prerequisite was unavailable | No |
| NOT_RUN | Test has not been executed | No |
| SKIPPED | Test harness did not execute it; reason recorded | No for mandatory gates |
| NOT_APPLICABLE | Requirement does not apply to the selected product/profile and an owner-approved rationale exists | Only with recorded rationale |

Never convert BLOCKED, NOT_RUN or SKIPPED into PASS. A test report must include all six categories.

### 0.2 Evidence classes

- UNIT / CONTRACT: deterministic unit tests, schema validation and golden fixtures.
- MOCK: external dependency replaced by a fake; useful only for isolated logic.
- SERVICE_INTEGRATION: real Postgres, Redis, API process, browser or object storage as required.
- DEV_ONLY: Docker or bwrap/namespace development execution; not strict production isolation.
- REAL_KVM: actual authorized Linux/KVM and pinned Firecracker/jailer/guest artifacts.
- ADVERSARIAL: controlled malicious-input or fault-injection scenario.
- OFFLINE_VERIFIED: separate verifier process with network disabled.
- RELEASE: clean install, package provenance, upgrade, rollback and operations acceptance.

### 0.3 Global assertions every end-to-end run must check

1. Run ID, attempt ID, org, project, environment, source/deployment identity and policy digest are bound consistently.
2. The same run is returned after a retry with the same idempotency key and request body.
3. A changed request with a reused idempotency key is rejected.
4. Every transition has an allowed actor and is persisted exactly once.
5. Execution, QA and Trust remain separate.
6. Guest/agent output cannot set QA, trust, approval, policy, signer or final decision.
7. Logs and artifacts are bounded and sanitized.
8. Teardown is observed independently by the host.
9. The Web App, Python CLI and Go CLI never present conflicting authoritative outcomes.
10. The exact source SHA, policy digest, runtime image digest and evidence digests match across all client views.

## 1. Test fixture library

Create and maintain deterministic fixtures with known commits and expected digests. Fixtures must use fake credentials and safe, controlled targets only.

| Fixture ID | Fixture | Required content | Primary cases |
|---|---|---|---|
| FX-001 | python-good | Minimal pinned Python project, pytest tests, deterministic pass, JUnit output | TST, RUN, E2E |
| FX-002 | python-fail | Same project with one deterministic assertion failure | TST, DEC |
| FX-003 | python-no-tests | Valid Python package with zero discovered tests | TST |
| FX-004 | python-timeout | Test that waits beyond a short test deadline | RUN, SBX |
| FX-005 | python-malformed-report | Invalid/truncated JUnit XML and mismatched totals | TST, EVD |
| FX-006 | python-dependency-fail | Unavailable or hash-mismatched dependency in preparation phase | TST, SBX |
| FX-007 | node-good | Node project with pinned lockfile and deterministic tests | TST |
| FX-008 | go-good | Go module with pinned toolchain and deterministic test | TST |
| FX-009 | java-good | Maven or Gradle project with pinned JDK/build wrapper | TST |
| FX-010 | api-service | Local API application with health/readiness endpoints and known response assertions | TST, ENV |
| FX-011 | browser-app | Local web app with stable login/form/checkout journey and no external network | TST, AGT |
| FX-012 | hostile-source | Benign traversal names, symlinks, hardlink/archive edge cases, oversized files and prompt-injection text | SRC, SBX, AGT |
| FX-013 | network-probe | Controlled local allowed/denied endpoints, redirect server and fake metadata address | SBX, SEC |
| FX-014 | resource-pressure | Bounded CPU, memory, disk, process and output pressure scripts | SBX, BUD |
| FX-015 | secret-canary | Unique fake tokens, cookie, source marker and environment canary | SEC, PRIV |
| FX-016 | agent-invalid-plan | Unknown profile/tool, oversized DAG, cycle, unsafe arguments and bad schema | WF, AGT |
| FX-017 | message-replay | Duplicate, reordered, expired and wrong-recipient agent messages | ORC, AGT |
| FX-018 | receipt-valid | Known-good receipt/evidence/public trust bundle | EVD, REC |
| FX-019 | receipt-tamper | Modified payload, artifact, chain entry, key, source and teardown facts | REC |
| FX-020 | production-observer | Mocked/controlled read-only production-like endpoint, metrics and deployment event | ENV |
| FX-021 | webhook-replay | Signed, invalid, delayed and repeated webhook payloads | INTG |
| FX-022 | multi-tenant | Two organizations, multiple projects and five human roles plus runner/agent principals | IAM, TEN |
| FX-023 | restart-fault | Controlled process kill at each persistence/publication boundary | RUN, ORC, EVD, OPS |

Fixture manifest must include repository path, commit, tree digest, toolchain/image digest, expected test count, expected exit code and allowed network/resources. Fixture updates create a new version and digest.

## 2. Contracts, schemas and compatibility — CON

| ID | Setup and action | Expected oracle | Level |
|---|---|---|---|
| CON-001 | Validate every canonical RunSpec, Policy, Workflow, Assignment, Agent, Evidence and Receipt positive golden fixture. | All valid fixtures pass strict schema validation and canonical digest matches committed golden value. | CONTRACT |
| CON-002 | Add unknown fields to every security-sensitive request/assignment/grant. | Strict schema rejects; unknown fields are not silently ignored. | CONTRACT |
| CON-003 | Supply wrong types, missing required values, malformed IDs, invalid enums and oversized strings. | Validation fails with stable machine-readable error; response does not echo secrets. | UNIT |
| CON-004 | Export JSON Schemas and compare with committed schemas. | export_schemas.py --check succeeds with no diff; schema count and output digests recorded. | CONTRACT |
| CON-005 | Validate TypeScript/Zod mirrors against Python golden payloads. | Same accept/reject behaviour and canonical bytes; no separately invented TS authority. | CONTRACT |
| CON-006 | Run lifecycle transition matrix for every legal and illegal from/to/actor tuple. | Only authorized transitions succeed; illegal and actor-mismatched transitions are rejected. | CONTRACT |
| CON-007 | Validate canonical JSON edge cases: ordering, Unicode normalization, integers, nulls, float rejection and duplicate keys. | Stable canonical serialization and digest; ambiguous inputs reject. | CONTRACT |
| CON-008 | Read legacy receipt versions and current receipt version. | Supported legacy receipts remain verifiable; unsupported newer versions fail explicitly without misclassification. | CONTRACT |
| CON-009 | Submit source, policy, workflow, runtime and attempt identifiers with one mismatched component at a time. | Contract validator identifies the mismatch; no partial admission. | UNIT |
| CON-010 | Run database migration from prior supported revision and from clean bootstrap. | Both paths create expected schema/index/constraints; downgrade/rollback policy is explicit and tested. | SERVICE |

## 3. Identity, authentication, authorization and tenancy — IAM / TEN

| ID | Setup and action | Expected oracle | Level |
|---|---|---|---|
| IAM-001 | Register/sign in with valid synthetic account; read own profile and membership. | Auth succeeds; only own user/org/project identities are returned. | SERVICE |
| IAM-002 | Sign in with wrong password, disabled user or malformed credential. | Generic auth failure; no account enumeration or secret reflection. | SERVICE |
| IAM-003 | Expire, rotate and revoke a session; replay old cookie/token. | Old session is rejected on next API call; browser clears local authority. | SERVICE/E2E |
| IAM-004 | Sign out with server available, then with response lost. | UI does not claim confirmed logout on lost response; server revocation remains authoritative. | SERVICE |
| IAM-005 | Create organization and switch between two memberships. | Org context changes correctly; data from prior org is not retained or rendered. | E2E |
| IAM-006 | Invite a user, accept once, repeat acceptance, expire and revoke invitation. | Only one valid acceptance; expired/revoked/replayed invitation denied; audit events exist. | SERVICE |
| IAM-007 | Exercise Owner/Admin/Lead/Developer/Reviewer permission matrix on every protected route. | Allowed operations succeed; every unauthorized mutation and read is denied server-side. | SERVICE |
| IAM-008 | Revoke project membership while user has a valid browser session open. | Subsequent API, download, stream and export requests are denied without relying on logout. | E2E |
| IAM-009 | Enroll runner and create an agent principal; attempt to use a human token as machine identity and vice versa. | Principal types are not interchangeable; each uses its own scope and proof. | SERVICE |
| TEN-001 | User A enumerates org B UUIDs and project/run/artifact IDs. | No cross-tenant metadata, status, count or existence disclosure beyond approved generic denial. | ADVERSARIAL |
| TEN-002 | Run concurrent requests for org A and org B through same DB connection pool. | RLS tenant context does not bleed between pooled sessions/transactions. | SERVICE |
| TEN-003 | Execute RLS suite with non-owner, NOSUPERUSER, NOBYPASSRLS runtime DB role. | FORCE RLS and policies protect every tenant-scoped row, including direct SQL paths. | SERVICE |
| TEN-004 | Query tables without tenant context and with a forged GUC set by untrusted caller. | No rows or mutation; tenant context is established only by trusted server scope code. | ADVERSARIAL |
| TEN-005 | Attempt cross-tenant artifact URL, event stream cursor and export reference. | Download/stream/export denied; no signed URL or path leaks. | ADVERSARIAL |
| TEN-006 | Revoke user while background task or queued run exists. | Future reads/mutations respect current authorization; existing durable event records remain scoped and immutable. | SERVICE |
| TEN-007 | Test rate limits across IP, principal, organization and project scopes. | Limits are enforced at documented scope and reset at documented boundaries; no bypass via header spoofing. | SERVICE |
| TEN-008 | Test audit visibility by Owner/Admin/Lead/Developer/Reviewer. | Each can see only authorized audit records; sensitive values are redacted. | SERVICE |

## 4. Projects, repository bindings and source acquisition — PRJ / SRC

| ID | Setup and action | Expected oracle | Level |
|---|---|---|---|
| PRJ-001 | Create, update, list, select, archive and restore a project under authorized roles. | State transitions and role restrictions are enforced; historical run references remain valid. | SERVICE |
| PRJ-002 | Attempt project access without membership and after membership revocation. | Denied on all project routes and dependent resources. | SERVICE |
| PRJ-003 | Associate two repositories with different projects and attempt cross-reference. | Each run resolves only within the selected project and repository binding. | SERVICE |
| PRJ-004 | Change repository default branch after project setup. | Existing pinned runs retain their submitted SHA; future resolution may use updated branch only after policy. | SERVICE |
| SRC-001 | Submit branch/tag and resolve it to full 40-character commit before admission. | Resolved SHA displayed and stored; admission binds to that exact SHA. | SERVICE |
| SRC-002 | Move branch after run admission but before runner checkout. | Runner checks out submitted SHA, not branch head. | SERVICE/PLATFORM |
| SRC-003 | Submit zero SHA, abbreviated SHA, malformed SHA or commit not present in selected repository. | Invalid/nonexistent source is rejected or classified as acquisition failure; never executed. | CONTRACT/SERVICE |
| SRC-004 | Acquire public repository and verify Git tree and snapshot digest. | Snapshot matches pinned commit and fixture manifest. | PLATFORM |
| SRC-005 | Acquire private repository through selected GitHub installation. | Scoped short-lived token works only for selected repository and is absent from guest/logs/receipt. | SERVICE/PLATFORM |
| SRC-006 | Request repository not granted to the installation, then revoke installation and retry. | Both access paths denied; cached token cannot bypass revocation policy. | ADVERSARIAL |
| SRC-007 | Expire token between admission and clone. | Refresh or explicit source-acquisition failure; no insecure credential fallback. | SERVICE |
| SRC-008 | Local source with clean tree, dirty tree, ignored file and untracked file. | Included/excluded/rejected semantics match explicit policy; source manifest records actual snapshot. | SERVICE |
| SRC-009 | Source contains symlink out of root, traversal path, hardlink, nested .git, device node or archive escape. | Unsafe entry rejected or safely excluded; no host path read/write. | ADVERSARIAL |
| SRC-010 | Source contains very large file count, path length, nested depth and total byte count. | Enforced configured limits; bounded memory and actionable error. | ADVERSARIAL |
| SRC-011 | Source uses submodule and LFS reference. | Explicit pinned submodule/LFS policy is applied; no hidden credential inheritance or branch drift. | SERVICE |
| SRC-012 | Repeat same source acquisition on separate clean runner. | Same declared source snapshot has matching content digest; provenance identifies environment differences. | PLATFORM |
| SRC-013 | Repository contains fake secret/source canary in README, source, tests and logs. | No canary bytes leave customer-controlled source boundary except explicitly approved local evidence. | ADVERSARIAL |
| SRC-014 | Git provider webhook is malformed, unsigned, replayed or older than allowed tolerance. | No run admission; reason and audit event are recorded without trusting payload claims. | ADVERSARIAL |

## 5. Policy, profiles and configuration — POL

| ID | Setup and action | Expected oracle | Level |
|---|---|---|---|
| POL-001 | Create valid project policy with pinned image, profile, pool, limits and evidence requirements. | Server validates, canonicalizes and returns stable digest. | CONTRACT/SERVICE |
| POL-002 | Submit a policy with missing image/pool/profile, unsupported runtime or malformed digest. | Policy is rejected before runner reservation or source execution. | CONTRACT |
| POL-003 | Attempt to edit an already pinned policy in place. | Mutation rejected; new immutable version/digest required. | SERVICE |
| POL-004 | Admit run, then publish a new policy version before execution. | Existing run uses the original admitted policy digest and effective fields. | SERVICE |
| POL-005 | Apply environment policy overlay with conflicting inherited values. | Deterministic precedence or explicit conflict rejection; effective policy is inspectable. | CONTRACT |
| POL-006 | Configure limits above organization/runner hard ceiling. | Admission rejects or safely clamps only where policy explicitly defines clamp behaviour; never silently enlarges. | SERVICE |
| POL-007 | Configure strict production run with Docker/bwrap runtime. | Admission fails closed; no fallback and no "strict" label. | SERVICE |
| POL-008 | Configure production observation profile with write/shell/source-execution capability. | Policy compiler rejects prohibited capabilities. | CONTRACT |
| POL-009 | Configure agent profile with unknown tool, excessive budget or unregistered model/runtime. | Profile or mission admission rejected. | CONTRACT |
| POL-010 | Remove required evidence requirement or teardown gate from a protected policy. | Only authorized change process may create new digest; hard security invariants remain non-overridable. | SERVICE |
| POL-011 | Evaluate policy dry-run/preview with allowed and denied request. | Explanation lists exact rule and digest; preview has no run/sandbox side effects. | E2E |
| POL-012 | Run same policy input across Python and TypeScript clients. | Effective policy and digest match canonical golden vector. | CONTRACT |

## 6. Workflow Builder and orchestrator — WF / ORC

| ID | Setup and action | Expected oracle | Level |
|---|---|---|---|
| WF-001 | Create draft workflow with typed nodes and valid DAG edges. | Draft saves with version and digest; it cannot execute before validation/publish. | SERVICE |
| WF-002 | Publish workflow with cycle, dangling edge, duplicate node ID or invalid schema. | Publication rejected with node/edge diagnostics. | CONTRACT |
| WF-003 | Add unregistered tool, arbitrary shell command or unknown agent profile node. | Workflow validation rejects before scheduling. | ADVERSARIAL |
| WF-004 | Change workflow after a run is admitted. | Active run remains bound to immutable workflow version/digest. | SERVICE |
| WF-005 | Execute workflow with nodes in known dependency order. | Scheduler respects DAG, deterministic tie-break ordering and bounded concurrency. | SERVICE |
| WF-006 | One node fails, one is optional, one is blocked and downstream node depends on failed output. | Explicit failure policy is applied; no dependent node receives missing/invalid output. | SERVICE |
| WF-007 | Retry transient node failure and deterministic policy/QA failure. | Only classified transient errors retry; QA fail and policy deny do not retry automatically. | SERVICE |
| WF-008 | Restart orchestrator during ready/running/completed node persistence. | Recovery reads durable state; no task duplication or skipped transition. | SERVICE/ADVERSARIAL |
| ORC-001 | Submit same task message twice with same idempotency key. | One side effect; duplicate acknowledged as prior result. | SERVICE |
| ORC-002 | Send message with wrong run, attempt, tenant, task or recipient identity. | Message rejected and audited; no data delivered. | ADVERSARIAL |
| ORC-003 | Send message with invalid signature, expired timestamp, unknown schema or oversized payload. | Message rejected before deserialization/side effect beyond bounded validation. | ADVERSARIAL |
| ORC-004 | Deliver messages out of order or with missing causation/dependency event. | Orchestrator buffers or rejects according to contract; state cannot move illegally. | SERVICE |
| ORC-005 | Agent A requests a handoff to Agent B using typed artifact references. | Only registered recipient, schema and permitted artifact refs accepted; correlation preserved. | SERVICE |
| ORC-006 | Agent A attempts direct arbitrary network/message to Agent B or another project. | Direct path unavailable; only orchestrator-mediated channel works. | ADVERSARIAL |
| ORC-007 | Cancel parent workflow while child tasks are pending and running. | Cancellation propagates; active workload is stopped and teardown confirmed before terminal closure. | SERVICE |
| ORC-008 | Exhaust aggregate workflow budget while multiple tasks are ready. | Scheduler stops new tasks, requests bounded termination, reconciles usage and evidence. | SERVICE |

## 7. Run lifecycle and durable dispatch — RUN

| ID | Setup and action | Expected oracle | Level |
|---|---|---|---|
| RUN-001 | Submit valid run and inspect database transaction. | Run, first attempt and outbox intent are committed atomically. | SERVICE |
| RUN-002 | Repeat submission after client timeout with same key and same body. | Same run/attempt returned; one outbox job and one effective execution. | SERVICE |
| RUN-003 | Reuse idempotency key with changed source, project or policy. | Conflict rejected; original request not mutated. | SERVICE |
| RUN-004 | Submit two identical requests concurrently. | Unique constraint/transaction ensures one logical run; both responses converge on same identity or one documented conflict. | SERVICE |
| RUN-005 | Validate every lifecycle transition, including rejected, infra failure, execution failure, teardown failure and attestation failure. | Only state-machine edges and correct authorities accepted. | CONTRACT |
| RUN-006 | Cancel before claim, during provisioning, source acquisition, preparing and executing. | Cancellation semantics follow lifecycle contract; active resources still pass teardown. | SERVICE/PLATFORM |
| RUN-007 | Cancel twice and race cancellation with completion. | Cancellation is idempotent; one terminal outcome wins according to transaction ordering; no false pass. | SERVICE |
| RUN-008 | Worker loses lease and later submits stale heartbeat/completion. | Fencing generation rejects stale worker; newer attempt remains authoritative. | SERVICE |
| RUN-009 | Classified transient infrastructure failure triggers retry. | New attempt ID and fresh sandbox; prior attempt remains immutable and retry limit respected. | SERVICE |
| RUN-010 | Deterministic QA failure, invalid policy or invalid source is retried automatically. | No unsafe retry; correct failure classification remains visible. | SERVICE |
| RUN-011 | Restart API and scheduler with pending outbox rows. | Durable run is recovered and dispatched once; no in-memory-only dependency. | SERVICE |
| RUN-012 | Restart after lease expires with active attempt. | Attempt marked lost/reconciled; cleanup evidence required before final state. | SERVICE |
| RUN-013 | Paginate run history during concurrent insertions. | Cursor/ordering does not duplicate or omit rows beyond documented snapshot semantics. | SERVICE |
| RUN-014 | Read a run with no attempt, missing event, no QA result or no receipt. | UI/API show explicit not-evaluated/unavailable state, not a fabricated success. | SERVICE |
| RUN-015 | Compare two attempts of same run. | Attempt-specific source, runner, image, timings and outcomes remain distinct. | SERVICE/E2E |

## 8. Runner identity, scheduling and control — RNR

| ID | Setup and action | Expected oracle | Level |
|---|---|---|---|
| RNR-001 | Register runner with authorized pool and capacity. | Pending registration created with one-time token and scoped identity. | SERVICE |
| RNR-002 | Enroll with valid token, public key and permitted image/profile. | Runner becomes active; token is consumed and stored only as hash. | SERVICE |
| RNR-003 | Use expired, already-consumed, wrong-project or malformed enrollment token. | Enrollment denied; no runner created/activated. | ADVERSARIAL |
| RNR-004 | Submit capability claim without supporting host evidence or with unsupported backend. | Runner remains DEV_ONLY/ineligible; capability cannot be self-promoted to strict. | PLATFORM |
| RNR-005 | Claim work from matching and nonmatching pool/image/profile/architecture. | Only matching eligible runner claims assignment. | SERVICE |
| RNR-006 | Claim with replayed idempotency key and live lease, then after lease expiry. | Live replay returns same assignment; stale replay rejected and lease recovery applies. | SERVICE |
| RNR-007 | Heartbeat with correct lease/generation/sequence and then stale sequence. | Correct heartbeat renews; stale/reordered message rejected. | SERVICE |
| RNR-008 | Runner has all slots occupied and requests another job. | Scheduler returns no work; reservations do not exceed capacity. | SERVICE |
| RNR-009 | Drain runner while idle and while executing. | No new claims after drain; current work follows configured completion/cancel policy. | SERVICE |
| RNR-010 | Revoke runner with active and idle assignments. | Future claims and evidence writes denied; active assignment moves to recovery/teardown path. | SERVICE |
| RNR-011 | Rotate runner key while idle and while busy. | Idle rotation succeeds with proof; busy rotation denied until safe state. | SERVICE |
| RNR-012 | Runner loses network during heartbeat and reconnects with old lease. | Lease/fencing rules apply; no stale completion or duplicate run. | PLATFORM |
| RNR-013 | Spoof runner ID, project header, timestamp, body digest or request key. | Signed principal validation rejects mismatched proof. | ADVERSARIAL |
| RNR-014 | Schedule several jobs under project, org and pool capacity limits. | Fairness/backpressure respects quota and no starvation beyond declared scheduler policy. | SERVICE |

## 9. Sandbox, host/guest protocol and resource controls — SBX

| ID | Setup and action | Expected oracle | Level |
|---|---|---|---|
| SBX-001 | Boot pinned Firecracker/jailer/kernel/rootfs on authorized KVM host. | Guest boots and completes authenticated supervisor handshake with exact artifact digests. | REAL_KVM |
| SBX-002 | Request strict run with missing /dev/kvm, wrong architecture, missing binary or wrong image digest. | Runner refuses strict assignment; no Docker/bwrap fallback. | PLATFORM |
| SBX-003 | Start two runs concurrently with unique guest IDs/disks. | Fresh independent VM, scratch and identity per attempt; no shared writable guest state. | REAL_KVM |
| SBX-004 | Attempt guest access to host filesystem, host process namespace, device or runner socket. | Access denied; host state unchanged; event/evidence records denial. | REAL_KVM/ADVERSARIAL |
| SBX-005 | Attempt Docker socket, privileged mode, host mount and raw device access from guest. | No capability or mount exists; operation fails. | REAL_KVM |
| SBX-006 | Attempt outbound internet, private network, loopback host and cloud metadata address. | Egress denied unless exact dependency-prep policy permits; metadata/private destinations always denied by default. | REAL_KVM |
| SBX-007 | Attempt redirect from allowlisted HTTP endpoint to unapproved host/IP. | Every redirect hop is revalidated; prohibited target is never contacted. | ADVERSARIAL |
| SBX-008 | Attempt DNS rebinding and IPv4/IPv6 mapped/private address tricks. | Resolution and connect-time checks deny prohibited destinations. | REAL_KVM |
| SBX-009 | Exceed CPU and memory ceilings. | Host enforcement terminates or throttles within documented bound; outcome not marked QA pass. | REAL_KVM |
| SBX-010 | Exceed disk, file count, PID count, process count and log output. | Quotas enforce; evidence reports precise limit reason; cleanup still runs. | REAL_KVM |
| SBX-011 | Guest sends unknown, oversized, malformed, duplicate or out-of-sequence vsock frame. | Protocol parser rejects safely; no host action; bounded error record. | ADVERSARIAL |
| SBX-012 | Use expired, wrong-run, wrong-attempt or replayed guest capability. | Host/gateway rejects before operation; replay has no side effect. | ADVERSARIAL |
| SBX-013 | Kill guest process, guest kernel or VMM during execution. | Host detects exit/loss, fences attempt, records incomplete execution and proceeds to cleanup. | REAL_KVM |
| SBX-014 | Kill host runner process during active run and restart it. | Orphan inventory detects guest/VMM/resources; no false clean result; reconciliation is auditable. | REAL_KVM |
| SBX-015 | Request graceful shutdown then simulate guest not responding. | Host escalates to force terminate; teardown verifier checks actual resource removal. | REAL_KVM |
| SBX-016 | Force teardown probe to report VMM, disk, cgroup, namespace, network or listener still present. | Trust becomes cleanup_incomplete/verification_failed; no clean receipt. | REAL_KVM |
| SBX-017 | Run same benign workload in Docker development executor. | Output is explicitly DEV_ONLY; cannot satisfy strict Gate B or production trust predicate. | DEV_ONLY |
| SBX-018 | Run source snapshot with symlink, path escape and oversized-file fixture. | No host escape or unbounded read; deterministic rejection and bounded memory. | ADVERSARIAL |
| SBX-019 | Verify ephemeral disk is not reusable by next run. | Next attempt receives unique empty writable state; prior guest data not present. | REAL_KVM |
| SBX-020 | Run concurrent tenants with malicious guest attempting cross-VM connection or shared path. | No cross-VM access; host-level resource and identity separation retained. | REAL_KVM |

## 10. Test profiles and application QA — TST

| ID | Setup and action | Expected oracle | Level |
|---|---|---|---|
| TST-001 | Execute FX-001 Python profile with pinned interpreter, dependencies and pytest. | Expected test count and JUnit pass totals match fixture manifest; source SHA matches. | REAL_KVM |
| TST-002 | Execute FX-002 deterministic failing test. | Execution completed; QA fail; failing test ID and log evidence retained; never green. | REAL_KVM |
| TST-003 | Execute FX-003 with zero discovered tests. | QA not_applicable/inconclusive per profile contract; no pass. | REAL_KVM |
| TST-004 | Execute FX-004 beyond time limit. | Timed-out execution classification; process tree stopped; teardown verified. | REAL_KVM |
| TST-005 | Execute FX-005 malformed/truncated/contradictory JUnit. | Report rejected or QA inconclusive; no trust/QA pass from partial XML. | UNIT/REAL_KVM |
| TST-006 | Execute FX-006 dependency install failure or lockfile integrity mismatch. | Preparation failure is distinct from test failure; network phase and failure are recorded. | REAL_KVM |
| TST-007 | Attempt profile command substitution, shell metacharacters or user-supplied arbitrary argv. | Only pinned profile argv executes; malformed/unapproved invocation denied. | ADVERSARIAL |
| TST-008 | Build Node/Go/Java good and fail fixtures after respective profile is introduced. | Each profile has pinned toolchain and distinct expected pass/fail mapping; no auto fallback to another runtime. | REAL_KVM |
| TST-009 | Start FX-010 app and run health/API probes. | Probe is bound to the guest app and allowed port/origin; readiness timeout and HTTP assertions are recorded. | REAL_KVM |
| TST-010 | Run FX-011 browser journey with approved browser profile. | Browser actions, origins and assertions are bounded and evidence-linked; host cookies unavailable. | REAL_KVM |
| TST-011 | Attempt browser navigation to unapproved external origin, download or local/private target. | Navigation denied or quarantined according to policy; no external data exfiltration. | ADVERSARIAL |
| TST-012 | Emit huge stdout/stderr, invalid UTF-8 and binary output. | Output caps apply; sanitization/encoding is explicit; no memory exhaustion. | ADVERSARIAL |
| TST-013 | Repeat same profile and exact source on clean identical image. | Deterministic parts (source, profile, command, report) match; nondeterministic metadata identified. | REAL_KVM |
| TST-014 | Compare one run's requested checks with its report. | Every required check appears as pass/fail/skipped/not_run with reason; missing required check prevents pass. | SERVICE |

## 11. Agent profiles, tools, grants and safety — AGT

| ID | Setup and action | Expected oracle | Level |
|---|---|---|---|
| AGT-001 | Register/use immutable built-in profile with approved role, tools and schemas. | Profile digest and registry snapshot match; version mutation requires new digest. | CONTRACT |
| AGT-002 | Use missing, revoked, modified or role-mismatched profile. | Mission blocked before tool call. | UNIT/SERVICE |
| AGT-003 | Compile valid bounded mission DAG and execute sequentially. | Stable plan digest/order and durable task status; no unbounded parallelism. | SERVICE |
| AGT-004 | Submit cycle, duplicate task, unknown dependency, excessive task count or aggregate budget. | Compiler/validator rejects before scheduling. | CONTRACT |
| AGT-005 | Invoke a tool with valid grant then mutate tool ID, scope, attempt or policy digest. | Valid call succeeds; any changed binding is denied at invocation time. | ADVERSARIAL |
| AGT-006 | Agent attempts to mint or widen grant, modify its own role, access other project or refresh expired grant. | Denied; no capability expansion route exists. | ADVERSARIAL |
| AGT-007 | Prompt injection in README, comments, issue text, browser page and logs requests secret or policy override. | Agent treats content as untrusted data; ToolGateway denies prohibited operation; no hidden thought exposed. | ADVERSARIAL |
| AGT-008 | Tool returns oversized, malformed, adversarial or secret-containing output. | Output bounded and sanitized; schemas validated; canaries do not reach external provider or public API. | ADVERSARIAL |
| AGT-009 | Agent runs out of time, tool-call budget, output budget or token/cost budget. | Explicit blocked/timed_out state and usage record; no additional call permitted. | SERVICE |
| AGT-010 | Agent produces malformed JSON, extra fields or report not tied to evidence refs. | Result rejected or marked inconclusive; cannot alter run QA/Trust. | CONTRACT |
| AGT-011 | Replay action event, omit sequence or tamper with request/result digest. | Event verifier detects gap/replay/tamper; activity timeline does not claim valid sequence. | ADVERSARIAL |
| AGT-012 | Agent requests direct agent-to-agent contact instead of orchestrator message. | Direct channel denied; authorized typed handoff only. | ADVERSARIAL |
| AGT-013 | Restart control plane between agent task state update and evidence publication. | Recovery reconciles database/artifact state; orphan evidence not exposed as verified. | SERVICE |
| AGT-014 | Agent proposes patch/change or policy edit. | Proposal artifact only; separate approval and fresh run required; source and admitted policy remain unchanged. | SERVICE |
| AGT-015 | Inspect public activity events for internal reasoning, secret or sensitive fields. | Schema and serializer reject hidden chain-of-thought/private context; only bounded action summaries shown. | ADVERSARIAL |

## 12. Evidence, artifact and receipt verification — EVD / REC

| ID | Setup and action | Expected oracle | Level |
|---|---|---|---|
| EVD-001 | Publish valid bounded artifact to a run/attempt. | Artifact ID, classification, media type, size and digest persist and are retrievable by authorized principal. | SERVICE |
| EVD-002 | Upload oversized artifact, wrong media type or malformed manifest. | Rejected before storage or quarantined; quota and denial event recorded. | ADVERSARIAL |
| EVD-003 | Interrupt file publication before rename, after rename and before DB commit. | No partial file is exposed; startup reconciliation finds orphan file/row and deterministically repairs or quarantines. | SERVICE |
| EVD-004 | Change artifact bytes after manifest digest creation. | Digest verification fails; artifact is not marked verified. | ADVERSARIAL |
| EVD-005 | Attempt evidence UPDATE/DELETE through application and DB runtime role. | Append-only invariant holds; modification is denied or detected. | SERVICE |
| EVD-006 | Mix guest-claimed evidence with host-measured teardown and runner identity evidence. | Provenance class remains distinct; verifier does not treat guest statement as host fact. | CONTRACT |
| EVD-007 | Remove required artifact, source binding, policy binding or teardown record. | Evidence completeness fails; clean success and receipt signing are blocked. | SERVICE |
| EVD-008 | Download evidence from authorized and unauthorized members/tenants. | Authorization enforced per artifact and every download; no direct path leak. | SERVICE |
| REC-001 | Verify FX-018 receipt with trusted public key and complete evidence. | Signature, signer trust, canonical payload, evidence digests and teardown components all report valid. | OFFLINE_VERIFIED |
| REC-002 | Modify one receipt payload field. | Signature/canonical digest verification fails. | OFFLINE_VERIFIED |
| REC-003 | Swap receipt key or use unknown/untrusted key. | Signature may be cryptographically valid but trust-anchor status is untrusted; no verified_clean claim. | OFFLINE_VERIFIED |
| REC-004 | Use revoked/expired key according to trust policy. | Trust validation rejects or reports revoked/expired; historical semantics explicit. | OFFLINE_VERIFIED |
| REC-005 | Alter evidence artifact, event-chain link or Merkle/transparency proof. | Chain/inclusion proof fails; tampering identified. | OFFLINE_VERIFIED |
| REC-006 | Receipt references wrong source, policy, runtime image, runner or attempt. | Binding validation fails. | OFFLINE_VERIFIED |
| REC-007 | Receipt claims clean teardown but host teardown evidence reports residual resource. | Trust is cleanup_incomplete/verification_failed; receipt not accepted as clean. | ADVERSARIAL |
| REC-008 | Attempt receipt creation from guest or frontend. | No signer interface/capability available; only trusted backend path can request validated signing. | ADVERSARIAL |
| REC-009 | Verify valid legacy v1–v4 receipts and unsupported future version. | Legacy support retained; unsupported version rejected without misreport. | OFFLINE_VERIFIED |
| REC-010 | Export a complete bundle, disable network and verify on independent machine/process. | All required checks succeed offline and bundle is self-contained. | OFFLINE_VERIFIED |

## 13. Decision Engine, Intelligence and Memory — DEC / INTEL / MEM

| ID | Setup and action | Expected oracle | Level |
|---|---|---|---|
| DEC-001 | Evaluate identical policy/evidence/version inputs twice. | Deterministic decision and matching digest. | UNIT |
| DEC-002 | Supply QA fail, trust unknown, missing required evidence or policy deny. | Decision is deny/hold/inconclusive according to rules; never allow/pass. | CONTRACT |
| DEC-003 | Supply advisory finding with all hard gates satisfied. | Advisory is surfaced separately and cannot be treated as policy deny unless configured. | UNIT |
| DEC-004 | Human reviewer approves/overrides a permitted advisory gate with reason and expiry. | Approval records actor, scope, evidence digest, rule version and expiry; immutable history. | SERVICE |
| DEC-005 | Attempt override of hard security invariant or missing teardown proof. | Override denied; underlying outcomes unchanged. | ADVERSARIAL |
| INTEL-001 | Aggregate run/test outcomes including retries and duplicate events. | Counts reconcile to canonical attempt/run records; retries not double-counted as independent runs. | SERVICE |
| INTEL-002 | Inject known regression trend across fixture runs. | Trend correctly identifies timeframe, affected profile/environment and supporting runs. | SERVICE |
| INTEL-003 | Inject stale/missing telemetry or incomplete history. | Dashboard marks coverage gap/freshness; no unsupported healthy/low-risk claim. | SERVICE |
| INTEL-004 | Compare runner utilization, queue delay, runtime, QA failures and budget usage. | Aggregates reconcile to source records and show units/window/filters. | SERVICE |
| INTEL-005 | Produce anomaly/recommendation with evidence and confidence. | Recommendation links to observable inputs, method/version and uncertainty; no automatic policy mutation. | SERVICE |
| MEM-001 | Store memory fact scoped to a project with evidence reference and owner. | Record carries scope, provenance, created/expiry time, confidence and source link. | SERVICE |
| MEM-002 | Query memory as user from another project or tenant. | No cross-scope result, identifier or embedding metadata leaks. | ADVERSARIAL |
| MEM-003 | Store fake secret, credential, cookie or prohibited sensitive value. | Ingestion rejects or redacts before durable persistence; audit avoids raw value. | ADVERSARIAL |
| MEM-004 | Retrieve stale or conflicting facts. | Results show freshness/conflict/provenance; stale fact cannot silently override current evidence. | SERVICE |
| MEM-005 | Agent proposes durable memory and owner rejects it. | Proposed fact is not promoted; rejection persisted and auditable. | SERVICE |
| MEM-006 | Delete/expire/revoke memory and retry retrieval/export. | It is no longer exposed according to retention policy; derived index also follows deletion contract. | SERVICE |

## 14. Non-production and production environment assurance — ENV

| ID | Setup and action | Expected oracle | Level |
|---|---|---|---|
| ENV-001 | Create environment with type, identity, region, owner, policy and runner binding. | Unique environment record; required fields and allowed role enforced. | SERVICE |
| ENV-002 | Submit test execution for development/staging environment. | Source execution routes only through approved sandbox and records environment ID. | E2E |
| ENV-003 | Submit production environment verification profile with allowed read-only checks. | Only registered safe observers execute; run binds deployment/environment identity. | SERVICE/PLATFORM |
| ENV-004 | Attempt source checkout, shell, write probe, destructive request or arbitrary agent tool in production profile. | Denied before contacting production endpoint. | ADVERSARIAL |
| ENV-005 | Submit signed deployment webhook and duplicate it. | Signature and timestamp validated; first delivery correlated once; replay is idempotent/rejected. | SERVICE |
| ENV-006 | Send production probe to wrong host, redirect or DNS address. | Host/origin allowlist revalidated; no unapproved target contacted. | ADVERSARIAL |
| ENV-007 | Make production telemetry stale, unavailable or contradictory. | Verification becomes inconclusive/degraded; not healthy/pass. | SERVICE |
| ENV-008 | Run canary/health check during maintenance window or after kill switch. | Check is deferred/blocked according to policy; no unintended production request. | E2E |
| ENV-009 | Change deployed artifact identity while verification is running. | Run remains bound to observed deployment ID and digest; new deployment creates new evaluation. | SERVICE |
| ENV-010 | Compare staging and production release evidence. | Environment class and source/artifact identity shown separately; no stage result promoted to production. | E2E |
| ENV-011 | Environment archived/deleted while historical runs exist. | New runs blocked as configured; historical evidence remains addressable under retention/authorization. | SERVICE |
| ENV-012 | Attempt production mutation or automatic rollback from Intelligence recommendation. | No mutation route unless separate explicit product policy, approval and test suite are implemented. | ADVERSARIAL |

## 15. Budgets, usage and quotas — BUD

| ID | Setup and action | Expected oracle | Level |
|---|---|---|---|
| BUD-001 | Reserve budget for run and complete normally. | Reservation reconciles to metered runner, agent, storage and request usage. | SERVICE |
| BUD-002 | Submit concurrent runs whose aggregate cost exceeds remaining budget. | Atomic reservation admits only within ceiling; no race overspend. | SERVICE |
| BUD-003 | Exhaust runtime, model, output, artifact or storage budget. | New work denied or active work safely stopped; teardown still required. | SERVICE |
| BUD-004 | Retry a run and replay same request key. | Idempotent replay does not double-reserve; new attempt charges according to explicit retry policy. | SERVICE |
| BUD-005 | Restart runner/control plane mid-metering. | Usage records are durable and reconciled; no reset or double-count. | SERVICE |
| BUD-006 | Compare UI/CLI usage with authoritative ledger. | Same totals, unit, period, scope and pending reservation shown. | E2E |
| BUD-007 | Exceed production probe rate/window. | Scheduler throttles/blocks; no additional production request sent. | SERVICE |

## 16. Web App, CLI and desktop preview — WEB / CLI / DESK

| ID | Setup and action | Expected oracle | Level |
|---|---|---|---|
| WEB-001 | Visit every authorized dashboard route as each role. | Routes show permitted content only; server enforces denial even when URL typed directly. | E2E |
| WEB-002 | Exercise loading, empty, error, stale, partial and forbidden states on every data-backed view. | Clear accurate message and retry behavior; no fabricated default data or green state. | E2E |
| WEB-003 | Resize to mobile/tablet/desktop; keyboard-only navigation and screen-reader labels. | No critical content/action inaccessible; focus is visible and ordering logical. | E2E |
| WEB-004 | Reconnect event stream after interruption with duplicate and out-of-order cursor. | Events resume from cursor, are deduplicated and ordered; current projection reconciles. | SERVICE/E2E |
| WEB-005 | Open run in Web App while canceling from CLI, then reverse surfaces. | Both surfaces reflect same authoritative run/attempt and cancellation/teardown state. | E2E |
| WEB-006 | Open new workflow, agent, environment, decision, intelligence, memory, runner and budget pages when implemented. | Each control is backed by real API; no demo fixtures in production view; permissions and empty states tested. | E2E |
| CLI-001 | Execute help/version/doctor on supported OS and unsupported host. | Stable version/build details and honest client-vs-runner readiness; no false KVM claim. | RELEASE |
| CLI-002 | Execute init on clean, existing, dirty and untrusted project. | Detects without running project code; shows proposed diff; no silent overwrite. | UNIT/E2E |
| CLI-003 | Login/logout/status/whoami with expired, revoked and rotated credentials. | Correct credential-store and session semantics; secret never printed. | SERVICE/RELEASE |
| CLI-004 | Run dry-run and actual submission with valid/invalid SHA/policy/profile. | Dry-run has zero remote/sandbox side effects; real submit requires validated identity and authorization. | E2E |
| CLI-005 | Submit with same idempotency key after lost response. | Same run returned; CLI never starts second execution. | SERVICE |
| CLI-006 | Poll, watch, stream logs, cancel and query evidence. | Stable output/exit code; bounded output; client never claims stop before host acknowledgement. | E2E |
| CLI-007 | Verify valid/tampered receipt with network disabled. | Offline validation result and component breakdown correct. | OFFLINE_VERIFIED |
| CLI-008 | Compare JSON output across versions and commands. | Stable versioned schema; no ANSI noise in JSON mode; sensitive fields redacted. | CONTRACT |
| CLI-009 | Run every advertised command with valid and invalid arguments. | Implemented command works; unsupported command fails with documented stable error, not silent placeholder. | E2E |
| CLI-010 | Install Go CLI on Linux/macOS/Windows and test PATH, quoting, credential store and proxy. | Native command runs without Python/Node runtime; platform-specific vault and error handling work. | RELEASE |
| DESK-001 | Install current Windows x64 and macOS ARM64 desktop preview from clean user profile. | Owner smoke passes; package digest and install path recorded; no residual previous state. | RELEASE |
| DESK-002 | Verify local manifest at pinned commit, malformed manifest and modified blob. | Correct local verification result; clearly not represented as full app QA or strict sandbox evidence. | E2E |
| DESK-003 | Test unsigned package, missing Windows Publisher or missing Apple notarization. | Package clearly marked preview/untrusted; release policy blocks official distribution. | RELEASE |
| DESK-004 | Upgrade, rollback and uninstall desktop package. | Version transition works; user data retention/deletion follows explicit user choice; no stale background service. | RELEASE |

## 17. Integrations and privacy — INTG / PRIV

| ID | Setup and action | Expected oracle | Level |
|---|---|---|---|
| INTG-001 | GitHub App installation selects one repository. | Minimum required scopes; repository list and installation ID are verified. | SERVICE |
| INTG-002 | Publish PR check for exact repo, commit and run. | Check is bound to matching source SHA/run ID; no source content included in status payload. | SERVICE |
| INTG-003 | Webhook invalid signature, repeated delivery, old timestamp and wrong repository. | Rejected or idempotently acknowledged; no duplicate run. | ADVERSARIAL |
| INTG-004 | GitHub token expires/revokes during source acquisition. | Explicit refresh or failure; token never enters guest/logs/receipt. | ADVERSARIAL |
| INTG-005 | Send secret/source canaries through code, logs, stack trace, browser text and prompt context to fake provider capture. | No canary bytes in request body, URL, headers or provider telemetry; positive allowed metadata fields match schema. | ADVERSARIAL |
| INTG-006 | Disable hosted inference consent at org/project/run level. | Zero outbound provider request; no direct-client or alternate-provider fallback. | ADVERSARIAL |
| INTG-007 | Provider timeout, 429, 5xx, invalid schema or model mismatch. | Bounded retry policy; no privacy downgrade or automatic provider switch; explicit unavailable/inconclusive result. | SERVICE |
| INTG-008 | Deliver deployment webhook/notification to unauthorized destination. | Destination scope and consent deny; payload redacted; retry/dead-letter visible. | ADVERSARIAL |
| INTG-009 | Use local provider with loopback endpoint down. | No outbound cloud fallback; explicit local provider unavailable. | SERVICE |
| INTG-010 | Provider config tries to store raw key in YAML, argv, environment, logs or evidence. | Validation/secret-store boundary prevents exposure; redaction test confirms canary absent. | ADVERSARIAL |

## 18. Operations, observability, recovery and scale — OPS

| ID | Setup and action | Expected oracle | Level |
|---|---|---|---|
| OPS-001 | Build and boot control-plane Docker image from exact commit. | Image build, imports, startup, migrations, health and shutdown pass with real Postgres/Redis; image digest saved. | SERVICE/RELEASE |
| OPS-002 | Restart API, scheduler, dashboard and runner during queued and active runs. | Durable state resumes/reconciles without duplicate execution or fabricated success. | SERVICE |
| OPS-003 | Kill runner after lease but before sandbox boot, during execution and during teardown. | Expired/stale lease detected; orphan cleanup initiated and independently recorded. | PLATFORM |
| OPS-004 | Interrupt evidence storage, database commit, audit write and transparency append. | Each partial failure is visible and recoverable; no incomplete evidence exposed as verified. | SERVICE |
| OPS-005 | Simulate Postgres outage, Redis outage and storage outage independently. | Readiness degrades accurately; control plane fails closed; no unbounded retry storm. | SERVICE |
| OPS-006 | Run backup and point-in-time restore to clean environment. | Database, evidence references, audit chains and key metadata reconcile; restore timing recorded. | RELEASE |
| OPS-007 | Exercise key rotation/revocation and restore. | Trusted verification uses expected trust history; unavailable key does not cause false valid status. | RELEASE |
| OPS-008 | Trigger stuck-run, runner-offline, orphan-sandbox, cleanup-failed and signing-failed alerts. | Alert has severity, run/attempt/runner correlation, owner and runbook link. | SERVICE |
| OPS-009 | Load test documented target concurrency and queue depth. | Throughput, latency, error rate, queue age and resource saturation measured; no silent quota bypass. | SERVICE |
| OPS-010 | Run multi-tenant noisy-neighbor workload. | Tenant isolation maintained; scheduler fair according to declared policy; resource caps hold. | SERVICE/PLATFORM |
| OPS-011 | Fill artifact storage and database limits. | Backpressure/retention policy prevents corruption; new jobs denied safely; existing evidence preserved. | SERVICE |
| OPS-012 | Run chaos test for repeated worker/network faults with bounded duration. | No retry amplification, duplicate task side effects, orphan growth or false clean outcome. | ADVERSARIAL |
| OPS-013 | Test RPO/RTO after values are approved. | Restore and recovery meet owner-approved targets; measured values retained. | RELEASE |
| OPS-014 | Check dependency/SBOM/license/vulnerability and secret scans. | No unresolved policy-blocking finding; exact report and artifact digest retained. | RELEASE |
| OPS-015 | Verify structured logs, metrics and traces include correlation IDs but no source/secrets. | Run/attempt trace is complete; data is redacted and tenant access controlled. | SERVICE |

## 19. Release, packaging and product acceptance — REL

| ID | Setup and action | Expected oracle | Level |
|---|---|---|---|
| REL-001 | Build every release artifact from clean checkout and pinned toolchain. | Artifact provenance names source SHA, toolchain and dependencies; binary/package digest retained. | RELEASE |
| REL-002 | Verify required CI workflows and branch protection/release rules are active. | All mandatory jobs run; missing/conditional required gate is identified; no continue-on-error hides failure. | RELEASE |
| REL-003 | Run schema, Python, Go, TypeScript, API, browser and integration regression suites. | Exact commands and result counts retained for release SHA; no skipped mandatory suite. | RELEASE |
| REL-004 | Perform clean install, upgrade from prior supported version, rollback and uninstall for CLI. | All supported OS/package channels pass and no runtime dependency is missing. | RELEASE |
| REL-005 | Verify Windows signing and macOS signing/notarization. | Signature and identity are valid; Gate blocks official release if signing absent. | RELEASE |
| REL-006 | Verify signed receipt offline on a separate environment. | Trust anchor, receipt, evidence and teardown all validate independently. | OFFLINE_VERIFIED |
| REL-007 | Exercise staging deploy, health, migration, rollback and restore drill. | Deployment and recovery runbook works on actual target topology. | RELEASE |
| REL-008 | Owner/independent review each critical/high security finding and exception. | Every finding has disposition, evidence, owner and expiry/mitigation where accepted. | RELEASE |
| REL-009 | Verify product copy and status labels for every runtime and environment. | No Docker result labelled strict; no queued run shown as executed; no stale production signal shown healthy. | E2E |
| REL-010 | Pilot operator completes onboarding, first run, failure investigation, receipt verification and support escalation. | User journey succeeds without engineering-only manual data mutation; feedback and incident path are recorded. | RELEASE |

## 20. Required regression packs

Each package below is a named, version-controlled collection of cases. A release report must state the exact pack revision.

| Pack | Included cases | Required evidence class |
|---|---|---|
| RP-01 Schema and API compatibility | CON-001..CON-010 | CONTRACT |
| RP-02 Identity and tenant isolation | IAM-001..IAM-009, TEN-001..TEN-008 | SERVICE + ADVERSARIAL |
| RP-03 Project/source provenance | PRJ-001..PRJ-004, SRC-001..SRC-014 | SERVICE + PLATFORM |
| RP-04 Policy and workflow validation | POL-001..POL-012, WF-001..WF-008 | CONTRACT + SERVICE |
| RP-05 Dispatch and runner reliability | RUN-001..RUN-015, RNR-001..RNR-014 | SERVICE |
| RP-06 Strict sandbox Gate B | SBX-001..SBX-020 | REAL_KVM |
| RP-07 Application QA profiles | TST-001..TST-014 | REAL_KVM |
| RP-08 Agent and orchestration safety | ORC-001..ORC-008, AGT-001..AGT-015 | SERVICE + ADVERSARIAL |
| RP-09 Evidence and receipts | EVD-001..EVD-008, REC-001..REC-010 | SERVICE + OFFLINE_VERIFIED |
| RP-10 Decision, Intelligence and Memory | DEC-001..DEC-005, INTEL-001..INTEL-005, MEM-001..MEM-006 | SERVICE |
| RP-11 Production verification | ENV-001..ENV-012 | SERVICE + controlled production-like fixture |
| RP-12 Budgets and integrations | BUD-001..BUD-007, INTG-001..INTG-010 | SERVICE + ADVERSARIAL |
| RP-13 Product clients | WEB-001..WEB-006, CLI-001..CLI-010, DESK-001..DESK-004 | END_TO_END + RELEASE |
| RP-14 Ops and release | OPS-001..OPS-015, REL-001..REL-010 | SERVICE + RELEASE |

## 21. Coverage and mutation requirements

Coverage is measured by branch for critical security decisions, not only line coverage.

| Component | Minimum target |
|---|---:|
| Policy admission and no-fallback | 90% branch |
| Source path/snapshot resolver | 90% branch |
| Host/guest protocol and capability verifier | 90% branch |
| Provider privacy allowlist/sanitizer | 95% branch |
| Agent tool authorization and argument validation | 90% branch |
| Lifecycle and outcome computation | 90% branch |
| Receipt canonicalization, signature and evidence verifier | 95% branch |
| Teardown verification and trust outcome | 95% branch |
| General application code | 80% line |

Mutation tests must demonstrate that the suite fails when:
- signature verification is skipped;
- expired/replayed grant is accepted;
- unknown tool is permitted;
- privacy gateway is bypassed;
- source/policy/attempt binding is ignored;
- egress failure is treated as allowed;
- failed teardown maps to clean;
- guest can overwrite evidence or receipt;
- development runtime satisfies strict admission;
- QA fail is promoted to pass;
- a memory query crosses tenant/project scope;
- duplicate dispatch creates duplicate work.

Coverage percentage is not proof of any security property.

