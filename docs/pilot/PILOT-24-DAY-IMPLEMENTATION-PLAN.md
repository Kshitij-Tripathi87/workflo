# Workflo — 24-Day BYOC SaaS Pilot Implementation Plan

**Planning baseline:** `main` at `639199678e403bde7e3060efcb563c3113f4e160` (30 November 2026)  
**Execution window:** 1–24 December 2026 (24 calendar days)  
**Target:** one customer-owned BYOC workflow from authenticated CLI submission through a real Firecracker/KVM run to an independently verified receipt  
**Implementation model:** one production writer at a time; automated tests after every increment; independent review for identity, tenancy, isolation, signing and receipt boundaries  
**Status:** execution plan; it does not claim the pilot is implemented or that prerequisites are available

> This plan is the current implementation schedule for the pilot. Older source snapshots and status entries elsewhere in the repository remain historical evidence; they do not override the baseline and status recorded here.

---

## 1. Pilot outcome

Deliver one narrow but real SaaS/BYOC pilot with these properties:

1. A user authenticates through the native Go CLI using the existing Workflo OAuth device flow.
2. The user selects an organization and project for which the server confirms active membership and role permission.
3. The CLI submits a repository URL and a full immutable Git commit SHA with an idempotency key.
4. The control plane creates a durable run, attempt and dispatch intent.
5. A separately authenticated customer-owned runner claims a fenced, time-limited assignment.
6. The runner fetches only the selected source revision using short-lived, repository-scoped credentials.
7. A fresh Firecracker/KVM microVM executes one pinned Python/pytest profile.
8. Host-side policy, evidence collection and teardown checks are performed independently of guest claims.
9. A trusted signer emits a receipt only after all required trust predicates pass.
10. The Go CLI verifies the receipt and evidence offline on a clean machine using an explicit trust anchor.

The pilot must distinguish **execution outcome**, **QA outcome** and **trust outcome**. A test failure may still produce trustworthy evidence. A passing test does not produce a trusted success if isolation, evidence integrity or teardown is unverified.

### 1.1 What this pilot is not

It is not a claim of full enterprise readiness, a hosted runner fleet, a complete QA automation product, an autonomous coding agent, a compliance certification, or a guarantee that software is defect-free. It does not include multi-language parity, automatic patch application, merge/deploy automation, billing, marketplace, a feature-complete dashboard or broad inference-provider support.

---

## 2. Repository baseline — what exists and what does not

The planning baseline is the connected GitHub `main` branch at `639199678e403bde7e3060efcb563c3113f4e160`. It is newer than the 8a21d4b snapshot cited in the master-context document.

| Area | Observed baseline | Pilot implication |
|---|---|---|
| Python CLI | `apps/workflo-cli/` exists | Preserve as behavior reference and compatibility path |
| Go CLI | `apps/workflo-cli-go/` and `go.mod` exist on main | Foundation provides help/version, doctor and offline run preview; authenticated run submission and receipt verification are not complete |
| Go OAuth | Draft PR #78 exists on branch `pilot/native-go-auth-device-flow` | Treat as work in progress until its full CI/test/security review passes; it is not in main at this baseline |
| Control plane | FastAPI/Python under `apps/control-plane/` | Keep it; add versioned APIs rather than rewriting it |
| Run admission | V1 run endpoint and durable run/attempt/outbox foundation exist | V1 currently uses API-key authentication; preserve V1 compatibility |
| Dispatch | `dispatch_service.py` invokes `workflo_executor.SandboxExecutor` | This is not the strict customer Firecracker path; it must not be used to satisfy the BYOC trust gate |
| Firecracker host | Python host package exists under `worker/src/workflo_worker_host/` | Reuse it behind a narrow runner adapter; do not rewrite the host in Go during this pilot |
| Runner control plane | No complete registered runner API/claim/heartbeat/complete path is evidenced in the baseline | Implement a versioned runner protocol and distinct runner principal |
| Identity | OAuth device flow and `User`, `Organization`, `Project` models exist | Existing direct `User.org_id` / `User.project_id` links are not multi-organization membership |
| Organization APIs | Existing org endpoints cover export/delete, not membership lifecycle | Add explicit membership authorization and minimal self/project discovery |
| RLS | Project-scoped PostgreSQL RLS SQL and transaction-local project context exist | Keep project-scoped RLS as defense in depth; prove it using a non-owner PostgreSQL runtime role |
| Receipt | Receipt V5 / DSSE-style contract and teardown records exist | Bind the actual runner/attempt/source/policy/evidence claims and prove offline verification |
| Dashboard | Next.js surface exists | No feature-complete dashboard before the trusted CLI-to-receipt path |

**Important current source finding:** `apps/control-plane/app/services/dispatch_service.py::execute_payload` calls `SandboxExecutor`. The Firecracker host library is a separate subsystem. Until a runner bridge connects them, a run through the existing V1 dispatch path is not proof of Firecracker/KVM execution.

**Important current test-evidence limitation:** the pilot status log reports that its previous local environment did not have `/dev/kvm`, Firecracker, jailer or a PostgreSQL client; PostgreSQL RLS and real KVM acceptance were therefore not exercised there. These are not treated as current-machine checks by this document. Reconfirm on the actual pilot host.

---

## 3. Architecture decisions for this pilot

### 3.1 Preserve and extend; do not replace

- Native customer CLI: Go, single binary, no Python/Node runtime required to invoke it.
- Control plane: existing FastAPI/Python.
- Customer host runner: existing Python Firecracker host as the first supported implementation, invoked through a narrow, typed adapter.
- Guest: existing guest engine and one pinned Python/pytest profile.
- Canonical contracts: existing Python schema package remains source of truth; Go types must be generated or tested as compatible mirrors.
- Isolation: fresh Firecracker/KVM microVM for every attempt. Docker, bwrap, namespaces-only, host execution and Windows local execution are development paths, never substitutes for strict pilot acceptance.
- Dashboard: defer substantial work. The CLI/API and evidence path are the priority; a minimal read-only API-backed status surface is optional only after the end-to-end execution path works.

Do not start a parallel Go Firecracker manager or rewrite the control plane for language uniformity.

### 3.2 SaaS identity and multi-tenancy are a security boundary

The pilot must support a user being an active member of one or more organizations. Organization/project identifiers supplied by a client are selectors, not proof of authorization.

Implement an explicit organization-membership relation with:
- unique `(organization_id, user_id)`;
- server-managed role and membership state;
- indexed organization/user lookup;
- a migration/backfill plan for existing `User.org_id` rows;
- no implicit privilege escalation based only on a client-supplied ID;
- authorization-negative tests for cross-organization and cross-project access.

The initial role vocabulary is `owner`, `admin`, `developer` and `viewer`. Define permissions centrally on the server; do not scatter role-string comparisons across routes.

| Capability | Owner | Admin | Developer | Viewer |
|---|---:|---:|---:|---:|
| Read organization/project metadata | Yes | Yes | Yes | Yes |
| Create and inspect runs | Yes | Yes | Yes | No |
| Cancel a run | Yes | Yes | Own runs only | No |
| Read logs, evidence and receipts | Yes | Yes | Project-authorized | Project-authorized |
| Configure project and runner policy | Yes | Yes | No | No |
| Manage membership and roles | Yes | Yes, except owner transfer | No | No |
| Transfer ownership / delete organization | Yes | No | No | No |

The role matrix is an initial pilot policy and must be represented in one authorization service with table-driven tests. Do not implement invitations or complex enterprise RBAC unless the execution path is already on schedule.

**Migration rule:** inspect existing organization data before backfill. Do not guess who should become owner. Existing `User.org_id` is evidence of an association, not proof of an intended new role. If a deterministic, approved owner mapping cannot be established, block destructive organization operations until an owner is explicitly assigned. Keep legacy columns during the pilot; do not drop them in the same change that introduces memberships.

**RLS rule:** authenticate the user, resolve membership and project access in the application, then set transaction-local project context before tenant data access. Preserve connection-pool isolation. PostgreSQL RLS must be exercised using a non-owner, non-superuser runtime role. SQLite tests are not substitutes.

### 3.3 Keep principal types separate

There are three independent principals:

1. **User principal:** OAuth access token, membership and role authorization.
2. **API-key principal:** existing V1 compatibility and explicitly scoped automation credentials.
3. **Runner principal:** machine identity with narrowly scoped enrollment/claim/heartbeat/complete permissions.

A user token must not become a runner credential. A runner token must not grant organization administration or general project browsing. Store only verifier material or a securely hashed token as appropriate; show plaintext machine credentials once, scope them, rotate and revoke them.

### 3.4 Separate access, entitlement and capacity

Do not equate a seat with authorization.

- Seat entitlement: whether a person can consume a paid seat.
- Role permission: what the person may do.
- Execution quota: permitted compute/time/run volume.
- Repository authorization: which GitHub repositories the runner can fetch.
- Evidence access: who can read logs, reports and receipts.

A paid seat grants none of the latter permissions by itself. Billing is deferred, but the data and service boundaries must not make seat status an authorization shortcut.


### 3.4.1 Request context and RLS ordering

The current OAuth JWT and `OAuthToken` row contain `organization_id` and
`workspace_id` snapshots. Once a user can belong to multiple organizations,
these values may represent only the default/initial context. They are **not**
authorization proof and must not override current database membership state.

For every user-authenticated organization/project request:
1. Validate the bearer token and resolve its subject to an active user.
2. Query the user's active `OrganizationMembership` for the requested
   organization; resolve the role server-side.
3. For a project selector, verify that the project belongs to that organization
   and that the role permits the requested action.
4. Only after authorization, bind transaction-local database context.
5. Execute resource queries with project-level context; do not reuse a context
   across requests or transactions.

The existing `app.current_project_id` remains the narrow context for runs,
attempts, results, artifacts, API keys and project-specific operations. Add
`app.current_user_id` for membership-row visibility and
`app.current_org_id` for authorized organization/project discovery. Project
RLS may permit project listing under a verified current-organization context,
while execution data remains project-scoped. Both settings must use
transaction-local `set_config(..., true)`, be reset automatically at
transaction end, and be tested with a small pooled connection pool across
alternating users and organizations.

Update `_PRODUCTION_RLS_POLICIES`, startup verification and the PostgreSQL
integration suite when the new policies are introduced. The application must
not set any of these GUCs directly from a client-supplied ID before validating
membership. The runtime PostgreSQL role remains non-owner, non-superuser and
non-BYPASSRLS. Membership writes are allowed only through a role-checked
service; a client cannot grant itself a membership or role by setting request
context.


### 3.5 Source, secrets and BYOK

For this pilot:
- GitHub installation/repository credentials remain host-side and short-lived.
- Remove repository credentials before guest start; never mount them into the guest.
- Production credentials are never made available to an untrusted test workload by default.
- Use synthetic test credentials, disposable services or customer staging credentials restricted to the exact dependency.
- No source code is sent to hosted models as a side effect of enabling BYOK.
- Provider credentials, if used for metadata-only or explicitly consented requests, belong in an OS credential store or approved secret manager, never ordinary config, logs, receipts, prompts or guest environments.
- Provider selection is allowlisted, TLS-verified and bounded by request size, output size, timeout, token and cost limits.
- Provider errors never silently trigger an alternate provider.
- Model output cannot authorize tools, runner actions or host operations.

Core M1 execution does not require LLM inference. BYOK should be tested for secret redaction and source-data boundaries, but a full model-provider marketplace is out of scope.

### 3.6 Strict execution and receipt trust

The runner protocol must bind an assignment to organization, project, run, attempt, runner, repository, full commit SHA, source digest, profile, policy digest, runtime/image digests, resource limits, expiry and nonce.

Required runner behavior:
- authenticated enrollment and revocation;
- capabilities and pinned runtime declaration;
- claim/lease/heartbeat with fencing against stale workers;
- cancellation and bounded completion;
- one new sandbox identity per attempt;
- short-lived source credentials;
- bounded output and evidence;
- fail-closed behavior if any required enforcement seam is missing.

The latest recorded worker hardening intentionally refuses strict signed assignments until a trusted assignment-signature verifier is configured. A nonempty signature string is not authentication. The pilot must implement and test trusted-key verification before admitting any strict customer assignment.

Configured paths and digest-to-path maps are not enough to authenticate a binary or image. Verify actual file content against pinned SHA-256 digests and address replacement/TOCTOU at the point of use. Network setup and cleanup need transactional rollback and quarantine/recovery for partial failure.

The MicroVM receipt must include the required eight teardown observations:
1. VMM exited;
2. VM stopped;
3. cgroups removed;
4. network namespace removed;
5. disk/workspace destroyed;
6. sockets/listeners closed;
7. capabilities expired or revoked;
8. process scope empty.

Only trusted host-side verification may authorize signing. Missing, unknown or incomplete teardown evidence means no clean-trust result and no successful verification claim.


### 3.7 BYOC deployment and evidence custody

The pilot deployment boundary is:

- **Workflo-hosted control plane:** user identity, organization membership, role checks, project/run metadata, durable admission/outbox, runner registry, status, audit metadata and receipt references. It does not execute customer test code.
- **Customer-owned runner:** runs inside the customer's AWS account/private VPC or authorized Linux/KVM host. The customer owns, patches and pays for the host, KVM capacity, local storage, network egress and disposable test dependencies.
- **Fresh Firecracker guest:** receives only the pinned source snapshot, approved profile, bounded test inputs and narrowly-scoped test credentials. It does not receive runner enrollment credentials, GitHub installation credentials, receipt-signing keys or Workflo control-plane secrets.
- **Runner connection:** outbound authenticated TLS to the control plane; no inbound public listener is required for the pilot. Runner identity is distinct from user identity and is revocable.

Source acquisition happens directly on the customer runner. Repository credentials are used only for fetch and are removed before guest execution. Workflo's control plane stores repository identity and immutable commit metadata, not source contents.

**Evidence default:** keep raw stdout/stderr, full test reports and potentially source-bearing artifacts in the customer environment or customer-controlled object storage. Upload only bounded, redacted status/evidence metadata and cryptographic digests to the Workflo control plane by default. If a pilot requires raw artifact upload, it needs an explicit customer setting, an allowlisted artifact type/size, redaction checks and retention policy. A digest/reference is not a substitute for the customer retaining the underlying artifact needed for an offline evidence check.

**Receipt signer:** the customer runner/host boundary must produce the host-observed attestation. Its signing key must be separate from guest and workload access, protected by an OS keystore or customer KMS where available, and enrolled to an explicit verifier trust anchor. The Workflo control plane must not sign claims about VM launch, policy enforcement or teardown that it did not independently observe. The verifier must display which runner key and trust anchor it accepted.

A valid signature means the holder of the trusted runner key attested to the signed claims; it is not a mathematical proof that a compromised customer host cannot lie, nor proof that the tested software is defect-free. The receipt and report must disclose this trust boundary.

Offline verification must work with network disabled on a separate clean machine and verify the signer trust anchor, canonical receipt, source/repository/full-SHA binding, policy/runtime/attempt binding, evidence hashes and lifecycle semantics.


Offline verification must work with network disabled on a separate clean machine and verify the signer trust anchor, canonical receipt, source/repository/full-SHA binding, policy/runtime/attempt binding, evidence hashes and lifecycle semantics.

---

## 4. Workstreams and ownership

One implementation agent is the active production writer. The human owner is accountable for scope, credentials, security exceptions, KVM access and final acceptance. Independent review is required for membership/RLS, machine identity, host isolation, signing and receipt semantics.

| Workstream | Responsible | Required outputs | Review |
|---|---|---|---|
| Architecture/integration | Implementation lead | Decision log, dependency graph, contract freeze, runnable increments | Human owner |
| Identity/tenancy | Implementation lead | Membership model/migration, role service, org/project discovery, tenant-negative tests | Human security review |
| Go CLI/API | Implementation lead | OAuth device auth, OS-vault refresh, authenticated API client, run/status/cancel/verify command contract | Automated Go tests + API contract review |
| Control plane | Implementation lead | Versioned user/project run API, idempotent admission, outbox bridge, runner routes | Human review of authz/tenant code |
| Runner/Firecracker | Implementation lead | Runner principal, claim/lease/fencing, strict host adapter, KVM execution | Independent host/security review |
| Evidence/receipt | Implementation lead | Bounded evidence, host teardown record, trusted signing, offline verifier | Independent verifier process + human |
| Security/regression | Implementation lead | Adversarial fixtures, negative authz tests, replay/idempotency/credential tests | Human review for high-risk findings |
| Minimal SaaS surface | Implementation lead | OpenAPI/SDK and, only if on schedule, a read-only dashboard backed by real endpoints | Browser/API tests |

Do not assign five AI models as if they were five employees. Use additional model reviews only when available and justified; they do not replace independent verification mechanisms or human acceptance.

Every task must have: ID, goal, allowed paths, no-touch paths, dependency, exact test command, pass criteria, evidence path, reviewer and stop condition.

---

## 5. 24-day schedule

**Day 1 is 1 December 2026. Day 24 is 24 December 2026.** This is an aggressive pilot schedule, not a guarantee. If an external prerequisite is unavailable or a security gate fails, dependent work is marked BLOCKED; tests are not simulated to preserve the date.

| Day | Date | Primary work | Deliverable / exit condition |
|---:|---|---|---|
| 1 | Dec 1 | Source truth and environment audit | Immutable main SHA; code/test inventory; confirm or block KVM, Firecracker/jailer, kernel/rootfs, signer/trust anchor, GitHub app access, PostgreSQL and deployment boundary |
| 2 | Dec 2 | Architecture and interface freeze | Pilot decision log; entity/principal diagram; role matrix; versioned API/runner contract outline; exact acceptance commands and owners |
| 3 | Dec 3 | Membership schema | OrganizationMembership model, unique/index constraints and schema migration strategy; legacy columns retained |
| 4 | Dec 4 | Membership migration and role service | Backfill dry-run/report; explicit owner mapping; centralized permission map; no ambiguous owner assignment |
| 5 | Dec 5 | Authenticated organization/project access | Self/org/project discovery API; authenticated project selection; 404/non-enumerating cross-org behavior |
| 6 | Dec 6 | Tenant/RLS security gate | PostgreSQL non-owner role test, pool-context isolation, two-org/two-project adversarial tests; no SQLite-only acceptance |
| 7 | Dec 7 | Native Go OAuth completion | Device login, refresh rotation, logout/revoke, OS credential vault; PR CI green; no plaintext fallback |
| 8 | Dec 8 | Typed authenticated Go API client | Bounded TLS client, bearer refresh, typed errors, stable JSON and exit codes, project context; redaction tests |
| 9 | Dec 9 | Versioned run admission API | User-authenticated V2/pilot route, server-side membership/project authz, immutable full SHA, idempotent run/attempt/outbox |
| 10 | Dec 10 | CLI run lifecycle | Native `run`, `status`, `cancel` against real API contract; V1 remains compatible; authz/idempotency tests pass |
| 11 | Dec 11 | Runner identity/enrollment | Separate runner principal; one-time enrollment or pre-provisioned scoped credential; hash-only verifier storage; revoke path |
| 12 | Dec 12 | Runner capabilities and claim | Capability validation, signed/attempt-bound assignment contract, lease claim and expiry |
| 13 | Dec 13 | Heartbeat/fencing/cancel | Lease renewal, stale-worker fencing, cancellation, bounded completion and replay/duplicate tests |
| 14 | Dec 14 | Strict dispatch bridge | Durable outbox dispatch to customer runner adapter; strict path does not invoke `SandboxExecutor`; missing runner fails closed |
| 15 | Dec 15 | Runner recovery and protocol adversarial tests | Oversize/replay/stale/cross-attempt messages rejected; crash recovery and new-attempt semantics verified |
| 16 | Dec 16 | Artifact and host integrity | Verify Firecracker, jailer, kernel and rootfs bytes against trusted pins; no path-only or self-declared digest acceptance; network rollback/quarantine |
| 17 | Dec 17 | Real KVM boot and guest handshake | Fresh Firecracker/jailer boot on authorized Linux x86_64 KVM host; authenticated attempt-bound vsock handshake |
| 18 | Dec 18 | Deterministic test execution | Exact commit source snapshot; one pinned Python/pytest profile; structured argv; bounded stdout/stderr/report/evidence |
| 19 | Dec 19 | Teardown, receipt and offline verify | Eight teardown checks; host-authorized signing; separate clean machine verifies receipt/evidence offline |
| 20 | Dec 20 | BYOC operating path | Install/configure runner on customer-owned host; enrollment/rotation/revocation runbook; no Workflo-hosted source execution |
| 21 | Dec 21 | Security/privacy acceptance | Tenant cross-access, credential canaries, source redaction, runner credential isolation, policy deny, evidence tamper and receipt replay tests |
| 22 | Dec 22 | Product surface and regression | SDK/OpenAPI plus real status/evidence API; optional read-only dashboard only if core gates are green; full targeted regression |
| 23 | Dec 23 | Independent pilot rehearsal | Clean checkout, exact pinned commit, fresh VM, complete artifacts, second-process verifier, capture immutable evidence digests |
| 24 | Dec 24 | Acceptance and pilot report | Requirement-by-requirement PASS/BLOCKED/NOT_RUN; residual risks; operator runbook; design-partner demo only if every hard gate passes |

### 5.1 Critical path

`KVM host + pinned artifacts + trust anchor`  
→ `membership and user/project authorization`  
→ `Go authenticated run admission`  
→ `runner identity and fenced assignment`  
→ `strict Firecracker dispatch`  
→ `source/test/evidence`  
→ `teardown verification`  
→ `signed receipt`  
→ `offline verification`.

Dashboard, BYOK and multi-language profiles are not on the critical path. Do not pull them forward at the expense of KVM, teardown or offline verification.

---

## 6. Hard acceptance gates

| Gate | Requirement | Evidence required | Failure meaning |
|---|---|---|---|
| G0 — Environment | Authorized Linux x86_64 KVM host, Firecracker/jailer and pinned guest artifacts, signing trust anchor, GitHub source access, PostgreSQL runtime role | Host inventory and artifact digests | BLOCKED; continue non-dependent tasks |
| G1 — Identity | User OAuth and explicit membership; roles enforced server-side; runner identity separate | Auth tests, two-org isolation tests, token revocation evidence | No SaaS pilot |
| G2 — Database | PostgreSQL RLS active under non-owner/non-superuser runtime role; transaction-local tenant context does not bleed | Real PostgreSQL integration results | BLOCKED; SQLite is not a substitute |
| G3 — CLI/API | Native Go CLI authenticates, selects authorized project, submits exact full SHA idempotently and polls/cancels | CLI transcript, OpenAPI fixtures, API tests | No native customer workflow |
| G4 — Runner | Enrolled runner, authenticated claims, lease/fencing, cancellation and recovery | Runner protocol tests and audit evidence | No strict dispatch |
| G5 — Real KVM | New Firecracker VM per attempt, authenticated guest, pinned source/runtime and enforced resource/network policy | Host logs, VM identity, kernel/rootfs/VMM digests and KVM test output | BLOCKED; mocks/dev namespaces do not count |
| G6 — Teardown | All eight host-side MicroVM teardown checks are positively verified | Structured teardown probe record | No clean-trust outcome |
| G7 — Receipt | Trusted signer binds source, policy, runtime, run/attempt, evidence and teardown; independent offline verifier passes | Receipt, evidence bundle, trust anchor and verifier output | No verified receipt claim |
| G8 — Security/privacy | Cross-tenant, secret, network, protocol, evidence and replay negatives pass | Reproducible test output and resolved findings | BLOCKED on critical/high findings |
| G9 — Pilot acceptance | One full run reproduced from a clean checkout and independently verified | Immutable evidence packet and human sign-off | Pilot remains incomplete |

A green unit suite, mock VM, Docker/bwrap run, CI sandbox job, CLI help page or model-generated assertion cannot satisfy G5–G7.

---

## 7. Required evidence packet

For the accepted demonstration, retain:

- repository URL, full lowercase commit SHA, source inventory and source digest;
- RunSpec and policy digest;
- organization/project/run/attempt/runner identifiers (no bearer tokens or secrets);
- runner capability snapshot and authenticated assignment proof;
- Firecracker, jailer, kernel and rootfs version plus SHA-256 digests;
- VM/sandbox identity, resource limits, network policy and guest protocol version;
- structured test command/profile and exit code;
- bounded stdout/stderr, test report and evidence manifest with per-artifact hashes;
- host-side lifecycle and all eight teardown checks;
- receipt envelope, signer identity, trust anchor and signature verification output;
- offline verifier output from a separate clean process with network disabled;
- exact test commands, exit codes and pass/fail/skip counts;
- environment class for each result: UNIT, MOCKED_INTEGRATION, LOCAL_INTEGRATION, REAL_KVM or OFFLINE_VERIFICATION.

Never include raw source code, repository credentials, runner secrets, OAuth tokens, private signing keys or production service credentials in the evidence packet.

---

## 8. External prerequisites and stop rules

The implementation lead must not invent or silently assume access to:
- an authorized Linux x86_64 host with usable `/dev/kvm`;
- verified Firecracker and jailer binaries;
- pinned kernel/rootfs artifacts and their trusted digests;
- network enforcement and cleanup capabilities;
- a signing key and independent trust-anchor distribution path;
- GitHub App installation/repository permissions and short-lived source credentials;
- PostgreSQL with an application role that does not own tables or bypass RLS;
- customer-approved staging/test dependencies and synthetic accounts.

If any prerequisite is missing, record the owner, exact missing item, consequence and next check. Complete independent work, but leave the dependent gate BLOCKED. Never use production secrets for convenience, never silently fall back to `SandboxExecutor`, and never report a mocked run as Firecracker acceptance.

Budget controls from the current master pilot context remain in force: do not exceed the USD 7.50 model/API ceiling or spend any protected reserve. That ceiling is not an infrastructure budget; it does not pay for KVM hardware, cloud compute, CI, storage, taxes or paid subscriptions. Record actual provider usage; do not claim a model was calibrated or used without evidence.

---

## 9. Daily engineering cadence

- **09:30 IST:** one primary outcome for the day, previous-day tests, blockers, path reservations and expected evidence.
- **13:00 IST:** short dependency review; resolve contract and environment blockers only.
- **18:00 IST:** implementation freeze for the day; run target tests and attach outputs.
- **19:00 IST:** integrate/rebase, update the decision/status log and adjust the next day's plan.

Every change is a small PR on a task branch. One production writer owns an implementation path at a time. Sensitive changes require independent review. Do not merge to `main`, deploy, publish a release or run destructive production operations without explicit authorization.

A status update must report exact base SHA, result SHA, changed paths, commands, exit codes, pass/fail/skip/not-run counts, environment class, evidence digests and remaining blockers. A PR merge is not pilot acceptance.

---

## 10. Current open decisions

These must be resolved on Days 1–2 and recorded in `docs/pilot/DECISIONS-AND-STATUS.md`:

1. Existing organization-user records: the exact backfill rule and how the first owner of each organization is identified.
2. Minimal role permissions and which project/runner/evidence actions are available to each role.
3. V2 user-run admission and project-discovery API contract, preserving V1 API-key behavior.
4. Runner enrollment method, machine credential format, rotation and revocation.
5. Trusted assignment-signature format/key source and host-side verification.
6. Artifact immutability/TOCTOU approach and network-policy transactional rollback.
7. Which customer-owned KVM host, Firecracker/jailer, guest image and signing trust anchor will be used for the pilot.
8. Whether the minimal status/evidence surface is an SDK/API only or includes a narrow read-only dashboard.

No code may guess an owner mapping, widen credential scope, change receipt trust semantics or downgrade a failed isolation gate to make the schedule appear green.

---

## 11. Completion statement

At Day 24, report one of these states:

- **PILOT_ACCEPTED:** all G0–G9 gates passed with a real KVM execution and independent offline verification.
- **PILOT_BLOCKED_EXTERNAL:** implementation is ready but a named external prerequisite (for example, KVM host or trust anchor) prevented real acceptance.
- **PILOT_INCOMPLETE_ENGINEERING:** one or more implementation or security gates remain open.
- **PILOT_REJECTED:** evidence shows an unsafe architecture or an unresolved critical security defect.

Only `PILOT_ACCEPTED` may be described as a completed BYOC pilot. The other states must be communicated plainly to customers and investors.
