# Workflo Production Readiness and Public Beta Exit Plan

**Document ID:** WF-REL-PLAN-003  
**Version:** 1.0  
**Planning date:** 14 December 2026  
**Applies to:** Workflo Web App, control plane, runner/host, execution profiles, agents/orchestrator, evidence/verifier, Python CLI, native Go CLI, Desktop preview, integrations and production-observation surfaces.  
**Authority:** Release-readiness companion to the Product Spec V1, Implementation Plan V2, Test Catalogue V1, Test Execution Runbook and accepted ADRs.  
**Status:** Required release plan. This document is not evidence that any release gate has passed.

---

## 0. Release rule

**Workflo does not enter public beta until the declared beta product scope is implemented, deployed to its intended production topology, and independently verified and validated against the required acceptance evidence.**

Public beta is a release decision, not a development environment. A successful build, green CI, working dashboard, admitted run, mocked runner, local mission, Docker fixture run or owner demonstration is not sufficient evidence of production readiness.

The product has two distinct readiness dimensions:

1. **Product completeness:** every promised user journey and feature in the approved beta scope works end to end, with correct permissions, state, UX, failure handling and support.
2. **Production assurance:** the deployed service, infrastructure, strict execution boundary, signing/trust chain, security controls, monitoring, backup/restore, incident response, operational recovery and release process work under realistic conditions.

Both must pass. A strong result in one cannot compensate for a failed or blocked gate in the other.

### 0.1 Non-negotiable invariants

- Execution, QA and Trust are separate result dimensions.
- A queued or admitted run is never displayed as an executed QA result.
- A test failure can be a completed execution with QA fail; an infrastructure failure is not a test failure.
- No test, unknown result, missing report, timeout, cancellation, lost lease, incomplete evidence or unverified teardown can become QA pass.
- Strict production-eligible source execution uses the Firecracker/KVM boundary required by ADR-0022. Docker and namespace/bwrap remain development/CI only. No automatic downgrade or fallback.
- Production assurance is a separate read-only-by-default workflow. It is not arbitrary test execution or a mutation permission.
- A guest, specialist agent, dashboard or CLI cannot declare its own evidence trusted or override policy, authorization, lifecycle or release decisions.
- A public beta feature must have a clear owner, support path, telemetry, kill switch/disable strategy and documented limitations.
- No mandatory gate is satisfied by NOT_RUN, SKIPPED, a mock, a stale report or a result from a different source SHA.
- No merge to the release branch, production deployment, key change or public release is implied by a green test run. These are explicit release-authorized actions.

### 0.2 Current baseline and known caveats

The A-to-Z product plan defines 22 feature areas, 18 dependency-ordered implementation phases, 167 implementation tasks, 259 acceptance cases and 23 fixture definitions. These are the product/engineering baseline, not proof that requirements are implemented or passed.

Known gaps to retain in the release assessment:

- The deterministic admission inspection mission is not customer application QA.
- The v2 runner protocol and development Docker execution are distinct from a qualified strict Firecracker/KVM production run.
- Docker-based execution tests can validate the development executor but cannot close the production isolation gate.
- The assignment-signing and lease-supervision changes are being developed on a separate implementation branch/PR; their full integration and release acceptance remain open until exact-head CI and independent review pass.
- The control-plane API image and deployed topology must be built, booted and tested with real production-like dependencies.
- Production signer custody, independent receipt verification, KVM host authorization, external security review, operational recovery and rollout authorization remain separate gates.
- Workflo must support both non-production execution/verification and production deployment/runtime assurance. It must not be narrowed to a CI-only testing product.

Recheck all PR heads, workflow runs and code before using this document as a release status report. Status is always tied to an exact candidate SHA.

---

## 1. Define and freeze the public beta scope

Before calling the product feature-complete, create one approved beta scope manifest. It must list every user-visible feature and classify it as:

- **BETA_REQUIRED:** part of the public beta promise; must be implemented and accepted.
- **BETA_LIMITED:** available with explicit limits, permissions, usage caps and support documentation; must pass its own acceptance cases.
- **BETA_DISABLED:** not exposed to beta users; API, UI navigation, CLI help, marketing and documentation must not imply availability.
- **NOT_IN_BETA:** explicitly deferred by product-owner decision with rationale, owner and target milestone.

No feature may be silently treated as done, optional or coming soon to bypass an acceptance requirement.

### 1.1 Feature completion matrix

Use F-01 through F-22 from the Product Requirements Specification. For each feature, the scope manifest must record:

1. Feature ID, feature name, beta classification and product owner.
2. User stories and user journeys that exercise it.
3. Required UI routes and states.
4. API endpoints, contract/schema versions and permissions.
5. Database tables, migrations, retention and tenant scope.
6. Services, workers, runners and integrations used.
7. Positive, negative, boundary, concurrency and recovery tests.
8. Test catalogue IDs and implementation task IDs.
9. Run evidence class required for acceptance.
10. Known limitations, feature flag, kill switch and rollback behaviour.
11. Support/runbook link and telemetry/alert coverage.
12. Reviewer, result, evidence bundle digest and accepted source SHA.

### 1.2 Beta feature acceptance expectations

| Feature area | Minimum bar before exposure |
|---|---|
| F-01 Identity, organizations and access | Authentication, sessions, role matrix, invitation lifecycle, revocation and server-side authorization. |
| F-02 Projects and source identity | Repository binding, immutable source SHA, least-privilege provider access and safe source acquisition. |
| F-03 Environment registry | Explicit environment identity, classification, ownership and policy association. |
| F-04 Policy and verification profiles | Versioned immutable policies, canonical digest, approval, validation and enforcement at the runner. |
| F-05 Workflow Builder | Validated, versioned workflow definitions; dependency validation; safe preview; bounded execution plan. |
| F-06 Agent profiles | Registered immutable specialist profiles, permissions, tools, versions and resource budgets. |
| F-07 Orchestrator and agent communication | Durable tasks, typed handoffs, correlation, idempotency, restart safety and human approval where required. |
| F-08 Runs and executions | One authoritative run/attempt lifecycle, event timeline, cancellation, retries and exact result semantics. |
| F-09 Sandboxing | Fresh strict Firecracker/KVM guest per production-qualified attempt, resource limits, isolation, cleanup and no fallback. |
| F-10 QA profiles | Deterministic approved profiles, pinned toolchains, structured results, pass/fail/inconclusive correctness. |
| F-11 Evidence and receipts | Append-only evidence, digest binding, host-measured teardown, isolated signer and offline verification. |
| F-12 Decision Engine | Evidence-bound deterministic hard gates and advisory decisions, rationale and immutable history. |
| F-13 Intelligence | Accurate trend/anomaly analysis with lineage, freshness and coverage; advisory only. |
| F-14 Memory | Explicit scopes, provenance, retention, revocation, deletion and tenant-isolated retrieval. |
| F-15 Runner management | Enrollment, identity, capability, eligibility, pool selection, capacity, drain, revocation and recovery. |
| F-16 Budgets and quotas | Transactional reservation, metering, concurrency ceilings, safe exhaustion and reconciliation. |
| F-17 Integrations | Scoped credentials, signature verification, replay defence, expiry, rotation, retries and audit. |
| F-18 Web App | All exposed screens backed by authorized live APIs; loading, empty, stale, error and denied states; accessible flows. |
| F-19 CLI and local tools | Advertised commands work, stable JSON/exit codes, secure credential store and cross-client parity. |
| F-20 Desktop preview/distribution | Explicit product scope; clean installation, provenance, signing/notarization and truthful separation from QA execution. |
| F-21 Observability and operations | Health, metrics, traces, alerts, audit, incident response, backup, restore, rollback and capacity. |
| F-22 Enterprise governance | Security administration, approvals, policy control, audit/export, retention and organization/project lifecycle. |

Decision and Intelligence have been described by the product owner as complete. Treat those as owner-reported implementation, not release acceptance: run feature-specific integration, data-lineage, determinism, stale-input and access tests against canonical run/evidence records. Do not rebuild them unless a requirement fails.

### 1.3 Feature-complete definition

A feature is **COMPLETE_FOR_BETA** only when:
- implementation is merged into the candidate source tree;
- contract and database changes are versioned and migration-tested;
- all linked mandatory acceptance cases have PASS or approved NOT_APPLICABLE results;
- required platform-level tests use the actual platform;
- negative permissions and failure paths pass;
- UI and CLI truthfully represent the state;
- telemetry, alerts, support notes and rollback/disable plan exist;
- no unresolved critical/high defect remains;
- independent review has accepted it where a trust boundary is involved.

Implemented, unit-tested, green CI and demo works are not synonyms for complete.

---

## 2. Production deployment architecture

The production topology must be drawn, reviewed and tested before it is provisioned. Exact hosting vendors and regions remain an infrastructure-owner decision; the controls below are mandatory regardless of vendor.

### 2.1 Required components and trust boundaries

1. **Public ingress:** TLS, managed certificates, WAF/rate controls, request size limits, bot/abuse controls and routing to the Web App/API.
2. **Web App:** stateless serving tier; no direct database credentials; user authorization remains server-side.
3. **Control plane API:** authenticated API service with schema validation, tenant context, audit and durable state transitions.
4. **PostgreSQL:** private network, encrypted storage and connections, automated backups/PITR, least-privilege runtime roles, real RLS and migration control.
5. **Redis/queue:** private network, authentication/TLS where supported, durability requirements documented, no use as the sole source of run truth.
6. **Private artifact storage:** encrypted object storage, scoped access, immutable/versioned publication where available, bounded downloads, retention and deletion controls.
7. **Runner control channel:** authenticated, mutually authenticated or equivalently strong identity, outbound-only connectivity where practical, short leases, replay protection and revocation.
8. **Strict runner hosts:** owner-authorized Linux x86_64 KVM machines, pinned Firecracker/jailer/kernel/rootfs/guest artifacts, host firewall and independent inventory/teardown verification.
9. **Guest execution:** fresh ephemeral VM and scratch disk per attempt; narrow protocol; no host signer or control-plane credential inside the guest.
10. **Key management:** separate key purposes and identities; signer private keys in approved KMS/HSM or protected signing service, not in guest, agent, client or ordinary database.
11. **Secrets manager:** runtime secrets delivered only to authorized processes, rotation and audit, no secret values in normal run artifacts.
12. **Telemetry:** metrics, logs and traces with redaction, correlation IDs, alert routing and retention.
13. **CI/CD and artifact registry:** protected branches, pinned actions/toolchains, image scanning, SBOM, provenance, signed release artifacts and controlled deployment identities.

### 2.2 Network zoning

- Public ingress cannot reach databases, Redis, runner-management ports, KVM management or signer endpoints.
- Control plane can access only approved persistence, queue, secret and artifact interfaces.
- Runner host has a narrow authenticated control channel and only the package/image sources required by the pinned profile.
- Guest traffic is denied by default. Dependency preparation, when necessary, is a separately authorized stage with allowlisted destinations, time/data limits and captured provenance.
- Test-stage egress is default-deny unless a named profile and immutable policy explicitly permit specific access.
- Block cloud metadata, link-local, private-network and control-plane endpoints from untrusted guests unless an explicit, reviewed capability is required.
- Production-observation workers can reach only registered production targets through explicit destination allowlists, DNS/IP revalidation, rate limits and time windows.
- No Docker socket, host filesystem, host credential, cloud credential or signer socket is mounted into a guest.

### 2.3 Deployment separation

Maintain separate accounts/projects/environments and credentials for development, CI/test, staging/pre-production, production service plane, strict runner fleet and customer-controlled runners, if offered.

No production data, secrets, signing keys or customer repository source are copied into CI or developer environments. Staging data must be synthetic or explicitly approved and minimized.

### 2.4 Environment inventory

Before beta, publish a sanitized inventory containing:
- region and hosting ownership;
- service and version inventory;
- image digests and configuration revision;
- network zones and ingress paths;
- database version, migration revision and backup policy;
- Redis/queue role and durability policy;
- artifact-store region, encryption and retention;
- secret and signing key references (never secret values);
- runner pool, KVM capability and Firecracker version;
- monitoring, alert destinations and escalation owners;
- dependency/support contacts and failure domains.

---

## 3. Mandatory production gates

Each gate is an independent decision. A mandatory gate cannot be waived by a higher aggregate score. A waiver, where policy permits it, must be explicit, time-bound, signed by the accountable owner and include compensating controls. Critical isolation, tenant-boundary, false-pass and signer-compromise conditions are not waivable for public beta.

### G0 — Candidate baseline and scope freeze

**Work**
- Freeze a release candidate commit and dependency lock state.
- Record exact PR ancestry and merged commits.
- Approve beta scope manifest F-01..F-22.
- Map every required user journey, task and acceptance case.
- Record the build and test environment inventory.
- Verify no dirty/untracked source or unreviewed generated contract change is in the candidate.

**Tests**
- clean checkout/build reproduction;
- full contract/schema export with clean generated diff;
- branch protection and required checks;
- dependency and toolchain lock verification;
- feature manifest completeness and case-ID coverage.

**Exit evidence**
- candidate SHA, dependency lock digests, SBOM input manifest, feature manifest, test map and independent source review.

### G1 — Contracts, data and migration safety

**Work**
- Canonical versioned schemas for API, event, workflow, policy, run, runner, agent, evidence, receipt, decision and client messages.
- Deterministic serialization and cross-language generation.
- Atomic admission/outbox/state transitions.
- Idempotency and attempt fencing.
- Backward-compatible contract migration strategy.
- Database migrations with explicit ownership and rollback/forward-fix strategy.

**Tests**
- golden serialization/digest vectors;
- schema unknown-field and malformed-input negatives;
- Python/TypeScript/Go parity;
- duplicate/replay/different-payload conflict;
- concurrent transitions and sequence gaps;
- migrate from previous supported release and clean bootstrap;
- backup restore against migrated schema;
- rejected migration and recovery.

**Exit:** no contract drift, no undocumented compatibility break and no untested migration.

### G2 — Authentication, tenancy and authorization

**Work**
- Role matrix for Owner/Admin/Lead/Developer/Reviewer plus runner and agent principals.
- Session expiration, rotation, logout and revocation.
- Invitation acceptance, expiry and replay rejection.
- Organization/project/environment scoping.
- Real RLS on every tenant-scoped table and object store/API access.
- Least-privilege database runtime roles; no superuser/BYPASSRLS application access.
- Authorization rechecked on API read/write, event stream, export, artifact download, background job and websocket.

**Tests**
- positive and negative permission matrix for every role and mutation;
- cross-tenant and cross-project enumeration attempts;
- revoked member/session during a run;
- pooled DB connection context reuse and missing-context tests;
- direct SQL under production runtime role;
- artifact and event download authorization;
- invite/token replay, expired session, CSRF/CSWSH where applicable;
- rate limit and account abuse;
- two-tenant adversarial browser journeys.

**Exit:** zero unauthorized reads/writes, zero cross-tenant leakage, revocation effective within the agreed session/propagation bound. UI-only checks do not count.

### G3 — Source, policy and workflow admission

**Work**
- Immutable source identity and exact full commit/tree digest.
- GitHub App/provider scope and credential brokering.
- Dirty tree, branch movement, submodule, LFS, symlink, path, oversized object and malformed archive behaviour.
- Immutable policy version and approval; resource/network/profile/tool limits.
- Workflow DAG validation, cycle detection, version binding and compiler determinism.
- Project/environment binding before admission.

**Tests**
- mutable branch moves after submit;
- unauthorized private repository and revoked installation;
- malicious path/symlink/submodule/LFS fixtures;
- untrusted commit/ref and replacement attempts;
- policy changed after admission;
- wrong project/environment/profile/image/pool;
- invalid DAG, cycle, unknown node/tool and excessive fan-out;
- replay with identical/different payload;
- source acquisition cancellation/timeout and partial-workspace cleanup.

**Exit:** every accepted run is bound to immutable source, policy, workflow and environment identities.

### G4 — Runner enrollment, identity and dispatch

**Work**
- One-time enrollment, key identity, rotation and revocation.
- Capability attestation and local pins.
- Signed assignment response and request authentication.
- Lease acquisition/renewal, heartbeat, sequence serialization, generation fencing and stale-claim rejection.
- Pool/capacity scheduling, runner drain, restart and re-enrollment.
- Host-only teardown credential is separate from runner/guest key.

**Tests**
- unsigned/altered assignment, unknown key ID, wrong key, wrong org/project/pool/image/profile;
- expired/revoked runner, stale generation, duplicate claim;
- claim retry and idempotent replay;
- heartbeat concurrency with events/artifacts;
- dropped response after sequence commit;
- lease expiry during source acquisition and workload;
- drain/revoke with active work;
- runner process restart and key rotation overlap;
- no claim when capability is insufficient.

**Exit:** real enrolled runner claims only valid work, renews safely and is fenced immediately when authority is lost.

### G5 — Strict Firecracker/KVM execution boundary

**Work**
- Authorized KVM hardware and access.
- Pinned Firecracker/jailer/kernel/rootfs/guest artifacts and provenance.
- Fresh VM, fresh disk and unique execution identity per attempt.
- Host CPU/memory/PID/disk/time limits and capacity reservation.
- Namespace/firewall egress policy and metadata/private/link-local denial.
- Narrow host/guest protocol with size, sequence, version and replay checks.
- No host credential/signer material in guest.
- Independent teardown inventory outside the guest.
- Strict mode fails closed; Docker is never a substitute.

**Tests**
- real boot and authenticated guest handshake;
- repeated fresh-VM isolation;
- source and report transfer through the intended channel;
- attempt/lease binding;
- malformed, oversized, replayed and out-of-order frames;
- host filesystem and device access denial;
- network egress negatives, DNS rebinding and metadata/link-local blocks;
- CPU, memory, process, disk and wall-clock ceiling enforcement;
- guest crash, hung guest, VMM exit, runner crash and host restart;
- force stop, disk cleanup, process/socket cleanup and orphan inventory;
- strict request on non-KVM host is rejected, not downgraded.

**Evidence level:** actual KVM platform integration with retained host-side measurements. Unit tests, mocks, Docker and strict_eligible=false do not satisfy this gate.

**Exit:** independent reviewer accepts Gate B evidence and proves zero guest survives a completed/cancelled/failed attempt.

### G6 — Deterministic application QA execution

**Work**
- Signed immutable test-profile manifests and pinned toolchains.
- Initial supported profiles explicitly listed for beta; do not advertise unsupported languages.
- Separate source, dependency-preparation and test stages.
- Structured JUnit/result validation and bounded logs/artifacts.
- App startup/readiness and API/browser checks only as approved profiles.
- Exact source/policy/runtime/test-profile/result binding.

**Required fixture scenarios**
1. all tests pass;
2. deliberate assertion failure;
3. zero tests collected;
4. collection/import error;
5. malformed or truncated JUnit;
6. dependency-install failure;
7. image/profile mismatch;
8. workload timeout;
9. user cancellation before start;
10. cancellation during source acquisition;
11. cancellation during execution;
12. runner disconnect/lease loss;
13. report upload interruption;
14. source mutation attempt;
15. artifact too large or unexpected file type.

**Expected semantics**
- pass fixture: execution completed; QA pass only after valid report and policy-required checks;
- failing test: execution completed; QA fail; preserve failed cases; do not infrastructure-retry a genuine assertion failure;
- zero tests or missing/malformed report: QA inconclusive/invalid, never pass;
- timeout/cancel: no QA pass; stop workload and verify cleanup;
- runner loss: infrastructure state; retain attempt; reconcile before retry;
- teardown failure: execution/trust failure; do not issue clean receipt.

**Exit:** each supported profile passes the entire fixture matrix on the strict runtime.

### G7 — Evidence, receipts and independent trust

**Work**
- Immutable evidence manifest with artifact ID, kind, size, media type, digest, producer class and source/attempt identity.
- Distinguish host-measured evidence from guest-claimed evidence.
- Atomic private artifact publication, download authorization and orphan reconciliation.
- Append-only event/evidence chain.
- Receipt schema and validate-before-signing.
- Separate assignment, runner identity, host teardown and receipt-signing keys; protected custody, rotation and revocation.
- Offline verifier with trust-anchor distribution and legacy receipt compatibility.
- No receipt for incomplete teardown, invalid evidence or unknown signer.

**Tests**
- payload/artifact tamper;
- wrong, missing, revoked and rotated key;
- wrong source SHA, policy digest, profile, runtime, runner, attempt or environment;
- missing, duplicate, oversized or unreferenced artifact;
- wrong media type or invalid JUnit;
- event sequence gap/replay;
- receipt verification offline on a separate clean machine;
- revoked signer and unsupported receipt schema;
- receipt not produced when teardown is failed/unknown;
- no guest/agent/client access to private signer.

**Exit:** independent offline verifier accepts the good package and rejects every negative fixture; trust is never inferred from a dashboard or guest result.

### G8 — Workflow engine, agents and orchestrator

**Work**
- Workflow compiler, immutable versions and deterministic schedule.
- Agent registry snapshot, signed task grants and tool gateway enforcement.
- Durable mission/task/message state.
- Typed orchestrator-mediated agent handoffs with sender/recipient, run/task, schema, correlation/causation and idempotency.
- Budgets, deadlines, cancellation and approvals.
- Crash recovery, exactly-once effect strategy and orphan reconciliation.
- Specialist profiles: planning, test design, app exploration, security checks, failure analysis, evidence review and reporting.
- Agent cannot change run lifecycle, QA, trust, policy or permissions.

**Tests**
- unknown agent/tool/profile/recipient;
- altered/expired grant;
- unauthorized tool and invalid input/output schema;
- message replay, wrong correlation, duplicate delivery and out-of-order state;
- budget exhaustion and parallel fan-out cap;
- agent timeout/cancel/retry;
- API/worker hard crash at every persisted transition;
- human approval expiry/rejection;
- agent malicious output or prompt-injected evidence;
- parent run QA/trust immutability after all mission outcomes.

**Exit:** every agent action is scoped, auditable, replay-safe and unable to override Workflo's authority.

### G9 — Decision, Intelligence and Memory

**Decision**
- Bind evaluation to immutable source, policy, workflow, profile, execution, QA, trust, evidence and findings.
- Define deterministic hard-gate rules separately from advisory recommendations.
- Explain every decision with evidence references, rule version, data coverage and approval identity.
- Stale, missing or incomplete evidence cannot produce allow/pass.

**Intelligence**
- Verify all data sources point to canonical runs/evidence.
- Validate freshness, aggregation windows, deduplication, outlier handling and confidence.
- Identify recurring regressions, flaky checks, trends, cost, duration and runner health.
- Recommendation cannot mutate policy or deploy/rollback.

**Memory**
- Explicit org/project/workflow/profile/run scopes.
- Provenance, freshness, source references and ownership.
- Sensitive data filtering, no secret retention, expiry/correction/deletion and revocation.
- Authorization before retrieval/ranking.
- Memory is never a permissions or policy source.

**Tests**
- deterministic same-input decision;
- changed policy/rule/evidence yields traceable new decision;
- stale/incomplete data forces inconclusive;
- cross-tenant/project retrieval denial;
- prompt-injected memory/evidence cannot change authority;
- expiry, correction, deletion and source revocation;
- Intelligence recomputation matches canonical source records.

**Exit:** all surfaced decisions/recommendations/memories are explainable, scoped, fresh and non-authoritative unless separately approved.

### G10 — Production environment assurance

**Work**
- Environment registration and identity proof.
- Signed deployment event intake and replay protection.
- Bind deployment to artifact/source, version, environment and release identity.
- Read-only-by-default production profile catalogue.
- Explicit target allowlists, DNS/IP revalidation, safe request methods, rate ceilings, concurrency caps and time windows.
- Kill switch and incident-safe disable.
- Synthetic/approved test data only; minimize telemetry collection.
- Maintenance window and incident mode semantics.
- Drift and deployment comparisons.

**Tests**
- spoofed deployment event, invalid signature and replay;
- environment/target mismatch;
- DNS rebinding and redirect to private/metadata endpoint;
- unapproved HTTP method or mutation;
- excessive rate/concurrency;
- stale or missing telemetry;
- partial production connectivity;
- deployment identity mismatch;
- kill switch during active probe;
- production account has no arbitrary source execution or unrestricted shell capability.

**Exit:** production assurance can verify approved deployment/runtime signals without becoming an unsafe test runner. Missing signals yield inconclusive.

### G11 — Web App, Python CLI, Go CLI and Desktop

**Web App**
- All beta screens are backed by live APIs and permission checks.
- Complete Overview, Projects, Environments, Workflow Builder, Workflow Agent Builder, Agents, Runs/Executions, Sandboxing/Verification, Decision, Intelligence, Memory, Runner, Budget, Audit and Settings areas according to beta manifest.
- Every screen has loading, empty, error, stale, permission-denied, offline/reconnect and partial-data states.
- Responsive, keyboard accessible, screen-reader tested, no sensitive data in browser storage/logs.
- Long lists, event streams and artifact rendering are bounded.

**Python CLI**
- Shared submit/status/logs/cancel/evidence/verify and supported project/policy workflows.
- Stable JSON schema and exit codes, noninteractive mode and redaction.
- Does not bypass shared API or impersonate runner.

**Go CLI**
- Only advertise implemented commands.
- Same API contract and result semantics as Web/Python.
- Secure credential store, refresh/revocation, platform builds and offline verification parity.
- No second lifecycle or source of truth.

**Desktop**
- Clearly described as local manifest verification unless actual sandbox execution is implemented and qualified.
- Clean install, signing/notarization, update, rollback and uninstall.
- Do not market local manifest checks as application QA.

**Tests**
- browser journey for each exposed route and mutation;
- role-based UI and direct API authorization;
- Web-to-CLI and CLI-to-Web same-run parity;
- cancel from one client reflected in the other;
- network interruption/reconnect, duplicate submit and lost response;
- accessibility and supported browsers;
- clean Windows/macOS/Linux installation as applicable;
- signing, artifact checksum and provenance;
- offline receipt verification and negative cases.

**Exit:** every public client surface reports the same authoritative state and never overstates product capability.

### G12 — Production operations and resilience

**Work**
- Health/readiness/liveness and dependency checks.
- SLOs, dashboards, alerts, escalation and on-call ownership.
- Structured logs, traces and metrics; correlation IDs; redaction.
- Queue depth, dispatch age, runner capacity, lease expiry, orphan sandbox, artifact failures and KVM host saturation monitoring.
- Database backup, point-in-time recovery and restore test.
- Redis/queue recovery and consistency reconciliation.
- Object store versioning/retention and orphan cleanup.
- Deployment rollback and schema compatibility.
- Key backup/recovery and emergency revocation procedure.
- Capacity and load profile based on expected beta concurrency.
- Incident management, security incident workflow, customer communications and status updates.
- Data export/deletion, retention and legal hold operations.

**Tests**
- kill API process during admission and artifact publication;
- kill worker during each lifecycle phase;
- database restart/failover and PITR restore;
- Redis loss/restart and queue reconciliation;
- object storage transient errors and retry/reconciliation;
- network partition between control plane and runner;
- region/zone/service dependency failure where relevant;
- runner pool exhaustion and burst traffic;
- restore and rollback rehearsal from a clean operator runbook;
- alert firing, routing, acknowledgement and escalation.

**Exit**
- Accountable operator accepts measured availability, latency, error, queue and recovery objectives.
- RPO/RTO are approved and demonstrated with evidence.
- No orphan sandbox, unaccounted artifact or ambiguous run is silently treated as success.
- Every P0/P1 alert has owner, route and runbook.

### G13 — Independent security, privacy and compliance review

**Review scope**
- Threat model and abuse cases.
- Authentication, sessions, RBAC and RLS.
- Source acquisition and connector credentials.
- API ingress, request signing, SSRF, redirects and DNS handling.
- KVM/jailer/guest/host boundary, egress and resource controls.
- Runner identity, key custody, signer and offline verifier.
- Agent tools, grants, orchestration and prompt-injection boundaries.
- Artifact storage, evidence privacy and retention.
- Production observation safety.
- Build/release pipeline, dependency supply chain and secrets.

**Required automated checks**
- SAST and type/lint checks;
- dependency vulnerability and license scanning;
- secret scanning on current tree and release artifacts;
- container/image scanning;
- IaC and cloud configuration scanning;
- API DAST and authenticated authorization testing;
- SBOM generation and provenance validation;
- cryptographic/key configuration review;
- fuzz/property tests on wire parsers, canonicalization, artifact manifests and receipt verifier;
- penetration test or independent adversarial review by a named reviewer.

**Exit**
- No open critical/high finding.
- Medium findings have owner, explicit acceptance, mitigation and expiry.
- No unresolved tenant isolation, remote code execution, secret disclosure, unauthorized production action, false-pass or signer-trust defect.
- Reviewer produces a signed report tied to the exact candidate SHA and environment.

### G14 — Staging qualification and public-beta authorization

**Work**
- Deploy the exact release candidate to staging using the production deployment workflow.
- Run the complete release suite against staged services and strict runners.
- Run full functional and negative journeys from a clean account and clean client install.
- Run smoke, load, soak, resilience and security tests.
- Verify backups, restore, feature flags, kill switches and rollback.
- Complete support/on-call dry run.
- Verify product copy, onboarding, privacy notice, limitation disclosure and incident contact.
- Prepare release notes, versioned docs and customer support runbook.
- Record product owner, infrastructure owner, security reviewer and operations approver decisions.

**Exit**
- Every mandatory gate G0–G13 is ACCEPTED.
- No required test is NOT_RUN, SKIPPED or BLOCKED.
- Exact production artifact digests match the accepted candidate.
- Rollback and kill-switch rehearsal passes.
- Public beta limits, support ownership, incident response and user communications are ready.
- Product owner explicitly authorizes public beta.

---

## 4. Cross-cutting test execution requirements

### 4.1 Test levels

Each requirement must be tested at the lowest useful level and at the real boundary where trust depends on it.

| Level | Proves | Does not prove |
|---|---|---|
| Unit | Local deterministic logic | Service integration or platform isolation |
| Contract/schema | Wire and version compatibility | Actual runtime behaviour |
| Service integration | Real service + database/queue interaction | Hypervisor/production platform |
| Browser/client E2E | Real user journey and authorization | Backend isolation by itself |
| Platform integration | Actual Docker/KVM/OS/cloud boundary | Independent security acceptance by itself |
| Adversarial | Negative and abuse cases | All production operations |
| Resilience/recovery | Failure and restoration | Correctness of untested product features |
| Independent verification | Evidence/receipt accepted separately | Full product usability |
| Release rehearsal | Candidate install/deploy/rollback | Long-term beta operational performance |

### 4.2 Required test result record

Every executed acceptance case must produce a record with:

- test case ID and exact test function/command;
- requirement/feature/phase/work-package IDs;
- candidate commit SHA and PR/merge ancestry;
- environment class and host/OS/architecture;
- application, API, DB, Redis, Docker/Firecracker, guest, CLI and browser versions as applicable;
- fixture IDs and immutable fixture digests;
- setup/preconditions and test data classification;
- start/end UTC timestamps;
- command and exit code;
- assertion count and PASS/FAIL/BLOCKED/NOT_RUN/SKIPPED result;
- expected and actual outcome;
- logs, JUnit, screenshots/browser traces, API/database assertions or platform proof;
- evidence artifact names and SHA-256 digests;
- failure/skip reason and issue ID;
- reviewer and acceptance disposition.

A test run with output missing, environment mismatch or stale source SHA is NOT_VALID and must be rerun.

### 4.3 Master test coverage

The Test Catalogue V1 remains the source of permanent acceptance IDs. It includes:

- CON — contracts and schemas;
- IAM/TEN — identity and tenancy;
- PRJ/SRC — projects and source;
- POL — policies;
- WF/ORC — workflow and orchestrator;
- RUN/RNR — lifecycle, dispatch and runner;
- SBX — sandbox/host/guest;
- TST — QA profiles;
- AGT — agents and tools;
- EVD/REC — evidence and receipts;
- DEC/INTEL/MEM — decision, intelligence and memory;
- ENV — environment assurance;
- BUD — budgets;
- WEB/CLI/DESK — clients;
- INTG — integrations;
- OPS — operations and recovery;
- REL — release.

All 259 acceptance cases and 23 fixture definitions must be reconciled against the scope manifest and final candidate. Existing tests may satisfy cases only when their assertions and evidence class match the catalogue oracle. Do not count test functions, parametrized examples or workflow jobs as acceptance cases without traceability.

### 4.4 Mandatory test commands and ordering

Use the exact commands and environment prerequisites from the Test Execution Runbook. At minimum, the final candidate must run:

1. contract export, golden vectors, schema compatibility and generated-diff check;
2. Python unit/integration suites for schema, control plane, worker engine, runner host, sandbox runtime, sandbox executor, agent tools/missions, isolation and verifier;
3. real PostgreSQL/RLS and migration/restore tests;
4. dashboard install, lint, typecheck, browser tests and production build;
5. Python CLI full suite and shared-run end-to-end tests;
6. Go CLI format, race-enabled tests, vet, supported cross-build matrix and API parity tests;
7. Docker development qualification as supplementary regression only;
8. real KVM Gate B and strict runtime scenario matrix;
9. offline evidence/receipt verifier positive and negative matrix;
10. production observation API and safety matrix;
11. authenticated multi-tenant browser journeys;
12. load, soak, fault-injection, backup/restore, rollback and incident rehearsal.

A command that did not run must be recorded as NOT_RUN with the missing prerequisite. A test skipped due to platform limitation does not pass its release gate.

### 4.5 Full-stack end-to-end journeys

The release candidate must pass each journey on the actual production-like topology.

**Journey A — Onboard**
- Create organization, invite users, assign roles, create project.
- Connect authorized repository, register environment and pin policy.
- Verify RLS and access boundaries after each step.

**Journey B — Non-production passing QA**
- Submit exact source SHA and policy version.
- Admit and dispatch to eligible KVM runner.
- Boot fresh guest, acquire source, execute pinned test profile, collect report.
- Verify teardown, evidence, receipt and offline acceptance.
- Confirm Web, Python and Go clients show matching results where those clients are in beta scope.

**Journey C — Non-production failing QA**
- Same workflow with one deliberate failing assertion.
- Execution is completed; QA is fail.
- Evidence proves the failed test.
- No false pass and no inappropriate infrastructure retry.

**Journey D — Cancel**
- Cancel before queue, during source acquisition and during guest execution.
- Stop request reaches host; workload is stopped; cleanup is independently confirmed.
- Run remains cancelled/inconclusive and no clean pass receipt is issued.

**Journey E — Runner and infrastructure loss**
- Kill runner, API, queue or guest at deterministic lifecycle checkpoints.
- Reconcile lease, attempt and sandbox.
- Retry only where policy permits and only on a fresh attempt/guest.
- No duplicate side effects or stale completion.

**Journey F — Evidence integrity**
- Alter report, source, image, policy, event, artifact, key and receipt independently.
- Offline verifier rejects every altered or incomplete bundle.

**Journey G — Agent orchestration**
- Execute a multi-step workflow with specialist agents and typed handoffs.
- Exercise retries, denial, timeout, budget, human approval and crash recovery.
- Agents cannot change parent run QA/trust or policy.

**Journey H — Decision and Intelligence**
- Evaluate canonical evidence; inspect rule versions and explanations.
- Introduce missing/stale/conflicting evidence and verify downgrade to inconclusive.
- Recompute trends and compare to source runs.

**Journey I — Scoped Memory**
- Store/retrieve within authorized scope.
- Attempt cross-project/tenant access, stale facts, deletion and malicious instructions.
- Confirm policy and authority do not change.

**Journey J — Production deployment verification**
- Ingest a signed deployment event for a registered environment.
- Run only approved read-only checks.
- Exercise invalid signature, replay, target mismatch, DNS rebinding, redirect, rate ceiling and kill switch.
- Confirm no arbitrary test command or mutating action is available.

**Journey K — Clients and integrations**
- Submit from one client, read/cancel from another.
- Exercise GitHub trigger/status, webhook delivery/replay, integration revoke and token expiry.
- Compare all immutable run and evidence identities.

**Journey L — Operate and recover**
- Trigger alerts, drain and revoke a runner, restore DB from backup, reconcile queue/artifacts and rollback a service release.
- Verify run histories and trust records remain consistent.

### 4.6 Concurrency, load and soak

Before beta, define the expected beta workload and measure:
- concurrent organizations and users;
- simultaneous run admissions;
- queue wait time and runner utilization;
- active guests per host and fleet capacity;
- API request rate, p50/p95/p99 latency and error rate;
- event-stream connections and reconnect volume;
- artifact size, throughput and download concurrency;
- agent concurrency, model usage and budget contention;
- database connection pool and lock contention;
- Redis latency, failover and backlog;
- memory, CPU, disk, network and host saturation.

Run baseline load, expected peak, burst, saturation and recovery. Confirm overload rejects or queues safely rather than violating resource limits. Run a soak test long enough to catch leaks, stuck leases, orphan guests, queue growth and key/session expiry. Record hardware, workload generator, dataset, run duration, seed, raw results and analysis.

Numeric SLO/SLA values must be approved by the owner before release. Non-negotiable security correctness has zero tolerance: false QA pass, unauthorized tenant access, unauthorized production mutation, untracked guest survival or guest access to private signer material.

---

## 5. Production security, privacy and data governance

### 5.1 Security release checks

- Threat model covers all public endpoints, identities, trust boundaries and agent tools.
- Strict tenant isolation independently exercised against real PostgreSQL and artifact storage.
- API authentication, authorization, CSRF/CORS, rate controls, request parsing, upload/download and SSRF boundaries reviewed.
- Runner assignment and completion messages authenticated, canonicalized and replay-protected.
- KVM host and guest isolation independently tested; no Docker fallback.
- Source acquisition resists path traversal, symlink escape, malicious submodules/LFS, oversized trees and mutable references.
- Egress, private IP, metadata and DNS/redirect paths tested.
- Signing keys separated by purpose and protected in approved custody.
- No secret appears in logs, events, prompts, browser storage, CLI arguments, evidence, receipts or crash dumps.
- Dependency/image/action provenance and software bill of materials generated and reviewed.
- Critical/high findings fixed and retested before candidate freeze.

### 5.2 Data protection

For each data class define owner, purpose, collection, region, access, retention, deletion and export:
- account and membership data;
- repository metadata and source bytes;
- environment/deployment metadata;
- run events, logs, reports and evidence;
- screenshots/browser traces;
- agent prompts/tool outputs;
- memory/embeddings;
- telemetry and operational logs;
- billing/usage data;
- support tickets and incident records.

Default to data minimization. Source bytes and customer secrets remain customer-controlled wherever the execution model allows. Hosted inference must follow explicit per-project and per-run consent, data allowlists and retention rules. The platform must have tested customer export and deletion workflows. Deletion must cover primary storage, derived indices and defined backup-expiry behaviour without corrupting audit/trust records.

Privacy documentation and data processing terms must reflect actual data flows, not planned future behaviour.

### 5.3 Key management

Maintain separate keys for runner assignment authentication, runner machine identity, host teardown acknowledgement, evidence/receipt signing, service-to-service authentication and user/session signing/encryption.

For every key record key ID, purpose, owner, creation/activation, storage location reference, allowed consumers, rotation overlap, revocation process and audit trail. Private key bytes must not be in source control, .env artifacts, database JSON, guest images, support bundles or normal application logs. Rotation and revocation must be tested against active and historical records. Historical receipt validation uses explicit trust anchors and does not silently trust an unknown signer.

---

## 6. Reliability and service-level objectives

Before staging acceptance, the Product Owner and Operations Owner must approve measurable objectives for:
- API availability and latency;
- run admission and queue delay;
- runner assignment/lease renewal success;
- execution start and completion time;
- cancellation acknowledgement and teardown completion;
- evidence/artifact publication success;
- receipt verification service availability;
- production observation freshness;
- backup RPO and restore RTO;
- incident acknowledgement and escalation.

The initial beta must also operate with the following hard correctness objectives:

| Invariant | Required outcome |
|---|---|
| False QA pass | Zero accepted false passes. |
| Cross-tenant disclosure | Zero unauthorized reads or writes. |
| Unauthorized production action | Zero. |
| Guest surviving a terminal cleanup claim | Zero. |
| Guest access to host signer/private credentials | Zero. |
| Accepted result with missing mandatory evidence | Zero. |
| Duplicate non-idempotent execution from request replay | Zero. |
| Unreconciled infrastructure failure silently marked completed/pass | Zero. |

Any correctness invariant breach triggers feature disablement or beta pause, incident response and a documented release requalification.

---

## 7. Staging qualification and release-candidate evidence

### 7.1 Candidate environment

Staging must mirror production in the security-relevant topology:
- same service images and configuration shape;
- same identity and tenancy enforcement;
- same database and queue architecture;
- same private artifact store and access model;
- same key-management interfaces, using staging-only keys;
- same runner image, Firecracker/jailer/kernel/guest stack and network policies;
- same alerting, log redaction, backup and deployment process.

No test may rely on production customer data. Use immutable synthetic fixtures and approved credentials.

### 7.2 Release evidence bundle layout

Create a retained, access-controlled bundle for the exact candidate SHA:

~~~text
release-evidence/<release-id>/
  manifest.json
  candidate/
    source-sha.txt
    dependency-locks.sha256
    generated-contract-diff.txt
    sbom/
    image-digests.json
    build-provenance/
  tests/
    catalogue-coverage.csv
    per-case-results/
    junit/
    browser/
    e2e/
    platform-kvm/
    security/
    load-soak/
    resilience/
  trust/
    receipt-positive/
    receipt-negative/
    offline-verifier/
    trust-anchors/
  operations/
    deployment.txt
    migration.txt
    backup-restore/
    rollback/
    alerts/
    incident-drill/
  reviews/
    security-review.md
    infrastructure-acceptance.md
    product-acceptance.md
    operations-acceptance.md
  release/
    go-no-go.md
    limitations.md
    runbooks/
    customer-support/
    rollback-plan.md
  SHA256SUMS
~~~

Each test record must name the exact candidate SHA and environment. Generate SHA256SUMS after evidence collection, verify it in a separate step, and sign the release manifest using the approved release signing process. Never include private keys or unredacted secrets.

### 7.3 Release report

The final report must contain:
- release ID and exact candidate SHA;
- beta scope manifest version/digest;
- all required test IDs and status counts;
- pass/fail/blocked/not-run/skipped totals;
- required test IDs still open (must be empty at authorization);
- platform/environment details;
- image, guest, policy, profile and dependency digests;
- security finding disposition;
- performance/load results versus approved SLOs;
- restore/rollback/incident rehearsal outcomes;
- KVM Gate B reviewer disposition;
- offline receipt verifier disposition;
- owner approvals;
- known beta limitations and feature flags;
- final GO or NO-GO and rationale.

---

## 8. Public beta rollout controls

Public beta begins only after G14 is accepted. Initial rollout should be controlled and reversible.

### 8.1 Beta safeguards

- Explicit allowlist/invitation or staged cohort mechanism.
- Separate beta organization/project creation path.
- Conservative queue/concurrency/resource quotas.
- Strict maximum run duration, artifact size, log size and retention.
- Feature flags for new profiles, integrations, agents and production observation.
- Per-feature kill switch and global run-admission pause.
- Disable production-observation workflows without disabling read-only access to historical evidence.
- Runner pool drain/revoke control.
- Model/agent usage budget and hard stop.
- Support/incident intake and status communication.
- Published acceptable-use, security/privacy, retention and limitations documentation.
- Clearly label beta availability, unsupported profiles, development-only tools and any unverified evidence class.

### 8.2 Rollout sequence

1. Internal production smoke with synthetic accounts only.
2. Internal end-to-end validation on strict KVM runners.
3. Limited invited design-partner cohort with monitored usage and daily review.
4. Expand cohort only after agreed reliability, security and support thresholds are met.
5. General public beta announcement only after owner review of the cohort report.

At each stage review incidents and security events; false/inconclusive outcomes; runner capacity and lease failures; orphan cleanup and evidence publication; user activation and workflow completion; support burden; spend and budget enforcement; SLO error budget; and rollout decision.

A security boundary failure, cross-tenant leak, unauthorized production operation, trusted-receipt failure or false pass triggers immediate pause and rollback/disable.

---

## 9. Go/No-Go decision

### GO is allowed only when all statements are true

- [ ] Beta scope is signed and complete.
- [ ] Every required feature F-01..F-22 is COMPLETE_FOR_BETA or explicitly and validly BETA_DISABLED/NOT_IN_BETA.
- [ ] All 259 acceptance cases are mapped to the approved scope; every mandatory case is PASS or formally NOT_APPLICABLE with rationale and owner approval.
- [ ] All 23 fixtures have immutable definitions and required positive/negative evidence.
- [ ] All 167 implementation tasks have an accepted disposition; no beta-required work remains open.
- [ ] All mandatory gates G0–G14 are ACCEPTED; no mandatory gate is BLOCKED, NOT_RUN or SKIPPED.
- [ ] Exact source, policy, profile, workflow, image, runner, attempt and evidence identities are bound and re-verifiable.
- [ ] Strict Firecracker/KVM Gate B passes on the authorized target host; no Docker fallback.
- [ ] Cancellation, lease loss, timeout, crash and teardown are independently qualified.
- [ ] Offline receipt verifier passes positive and negative cases on a separate machine/process.
- [ ] Real PostgreSQL RLS and cross-tenant tests pass under production runtime roles.
- [ ] All supported client journeys pass and state matches across clients.
- [ ] Production read-only assurance passes its safety and kill-switch matrix.
- [ ] Decision, Intelligence and Memory pass data lineage, permission and non-authority tests.
- [ ] Backup, restore, rollback, runner drain/revoke and incident drills pass.
- [ ] Load/soak meets owner-approved SLOs and capacity limits.
- [ ] Independent security review has no unresolved critical/high findings.
- [ ] SBOM, build provenance, artifact signing, key custody and vulnerability disposition accepted.
- [ ] Product, Infrastructure, Security and Operations owners sign the candidate report.
- [ ] Support, privacy, limitation, escalation and customer communications are ready.
- [ ] Explicit product-owner release authorization is recorded for public beta.

If any item is false or unknown, the decision is **NO-GO**.

### Approval authorities

| Approval | Accountable authority |
|---|---|
| Product completeness and beta scope | Product Owner |
| Service deployment, database, network, backup and recovery | Infrastructure/Platform Owner |
| Tenant isolation, KVM, runner, signer, evidence and security review | Independent Security Reviewer |
| Alerts, incident response, capacity, restore and rollback | Operations Owner |
| Public beta launch | Product Owner, after the above approvals |

A single person may hold multiple roles only if the organization explicitly accepts that separation-of-duties risk and the independent security review remains independent.

---

## 10. Execution order from the current implementation

Do not start by rebuilding every feature at once. Finish dependencies in the order below while parallelizing infrastructure and review preparation.

### Track A — Shared execution and trustworthy results

1. Close the active signed-assignment/lease protocol changes and all exact-head CI.
2. Finish real runner-to-executor handler wiring, source cancellation, workload cancellation and host teardown acknowledgement.
3. Run complete development Docker QA only as a bridge/regression.
4. Execute real source-bound pass/fail/zero-test/timeout/cancel scenarios on the authorized development host.
5. Persist complete structured results and artifact references to the authoritative run.
6. Prove Python/Web/Go client parity and duplicate/replay safety.
7. Keep trust explicitly unknown until the strict host and independent verifier gates pass.

### Track B — Strict production runner

1. Reserve and authorize a KVM-capable Linux host.
2. Pin Firecracker, jailer, kernel, rootfs, guest and host runtime artifacts.
3. Complete host supervisor, guest protocol, limits and network policy.
4. Run Gate B integration and adversarial tests.
5. Implement independent teardown inventory/reconciliation.
6. Integrate signer custody and offline verifier.
7. Complete independent review.

### Track C — Product functionality

1. Reconcile all F-01..F-22 against live code and accepted APIs.
2. Complete workflow builder, specialist profiles and orchestrator handoffs.
3. Integrate Decision and Intelligence with canonical runs/evidence.
4. Implement scoped Memory and lifecycle.
5. Complete production environment registry and read-only assurance.
6. Complete Web App UX, Python CLI and Go parity for every beta-exposed action.
7. Complete budgets, integrations, audit, operations and governance.
8. Finish Desktop preview only to the declared scope; do not equate manifest verification with QA execution.

### Track D — Production and beta operations

1. Approve architecture, hosting, regions, quotas and SLO/RPO/RTO.
2. Provision staging and production-like dependencies with secret manager and protected network.
3. Build/migrate/boot all exact release images and validate readiness.
4. Complete security, privacy, load, soak, backup and restore.
5. Exercise deployment rollback, global run pause, runner drain and key revocation.
6. Run release candidate evidence collection and independent verification.
7. Sign Go/No-Go and launch only after explicit authorization.

### Parallel work policy

Infrastructure owner may provision/test production dependencies while the single active code writer completes the runner and application backlog. Independent reviewer may review completed trust-boundary slices. Do not have multiple writers independently mutate the same contracts, migrations or dispatch lifecycle.

### Stop conditions

Stop execution and open a release-blocking defect if:
- source/policy/runner identity differs from the admitted values;
- a workload continues after cancellation or lease loss;
- cleanup cannot be proven;
- evidence or receipt digest/signature is invalid;
- RLS or authorization permits cross-tenant access;
- strict execution attempts fallback to Docker or a weaker boundary;
- a production probe exceeds its policy or attempts mutation;
- budget or resource limits are exceeded;
- a client shows a result that the authoritative API does not contain.

Do not mask a stop condition with retries, a green dashboard, manual database edits or a new run ID.

---

## 11. Documents and records that must stay synchronized

The following are one documentation system and must refer to the same candidate and release status:

1. docs/product/WORKFLO-PRODUCT-SPEC-V1.md — promised product behaviour.
2. docs/engineering/WORKFLO-IMPLEMENTATION-PLAN-V2.md — feature implementation and dependency phases.
3. docs/quality/WORKFLO-TEST-CASE-CATALOG-V1.md — permanent acceptance cases and fixtures.
4. docs/quality/WORKFLO-TEST-EXECUTION-RUNBOOK.md — executable commands, ordering and evidence capture.
5. docs/quality/WORKFLO-TRACEABILITY-INDEX.md — feature/task/test/source mapping.
6. docs/engineering/WORKFLO-WORK-PACKAGE-TEMPLATES.md — task and acceptance contract.
7. docs/release/WORKFLO-PRODUCTION-READINESS-AND-BETA-EXIT-PLAN.md — deployment, qualification and public beta gate.
8. docs/pilot/PRODUCTION-CLOSURE.md — current pilot blockers and evidence.
9. docs/pilot/KVM-TEST-HOST-REQUIREMENTS.md — authorized strict platform prerequisites.
10. Release evidence bundle for the exact candidate SHA.

When status changes, update the source-of-truth record and all impacted traceability/report files. Do not copy historical test counts forward as current results.

---

## 12. Current release decision template

Every candidate must use this structure:

~~~text
Release ID:
Candidate SHA:
Beta scope manifest + digest:
Build provenance:
Deployment environment:
Test catalogue version:
Acceptance cases: PASS / FAIL / BLOCKED / NOT_RUN / SKIPPED
Fixtures: PASS / FAIL / BLOCKED / NOT_RUN / SKIPPED
G0–G14: ACCEPTED / REJECTED / BLOCKED
KVM Gate B reviewer:
Offline receipt verification:
Independent security review:
Database RLS and recovery:
Client parity:
Production observation:
Load and soak:
Backup/restore/rollback:
Critical findings:
High findings:
Accepted limitations:
Product Owner:
Infrastructure Owner:
Security Reviewer:
Operations Owner:
Final decision: GO / NO-GO
Decision timestamp:
Decision evidence digest:
~~~

**Default final decision is NO-GO until every required item is evidenced and signed.**


---

## 8. Commercial and general-availability readiness (G15)

This gate applies before public self-service signup or paid general availability. It is not a reason to invent billing features in the engineering pilot before the product owner has approved pricing, customer terms and the target markets.

**Work**
- Approve the target customer, packaging, pricing metric and usage limits.
- Make entitlements authoritative in the backend; the frontend never grants paid capability.
- Select one supported payment provider for the initial markets.
- Create payment orders server-side using plan/price records, not browser-supplied amounts.
- Verify provider signatures; process webhooks idempotently with event IDs, replay protection and out-of-order handling.
- Implement subscription state, grace periods, cancellation, upgrades/downgrades, refunds, invoices and payment failure paths.
- Reconcile provider transactions against the internal ledger; support delayed, duplicated and missing webhook delivery.
- Publish reviewed Terms, Privacy Notice, acceptable-use rules, cancellation/refund terms, and DPA/SLA/subprocessor material where applicable.
- Define customer onboarding, support intake, escalation, account suspension, data export/deletion and customer communications.
- Have qualified tax/legal reviewers approve the jurisdictions and transaction treatment before accepting payment.

**Tests**
- successful, failed, abandoned and delayed checkout;
- forged browser success redirect cannot grant entitlements;
- invalid signature, duplicate, replayed and out-of-order webhook;
- payment success followed by delayed/missing webhook and reconciliation;
- renewal failure, grace, cancellation, plan change and refund;
- tenant cannot read or alter another tenant's invoices, payment methods, usage or entitlements;
- usage cap and hard-stop behaviour under concurrent requests;
- invoice/tax calculation and export against approved accounting requirements;
- account closure, data export/deletion and contract/support flows.

**Exit**
- The exact pricing, entitlement and payment state machines are approved.
- Provider sandbox and reconciliation suites pass, and production webhook secrets are stored/rotated through the approved secret system.
- Customer-facing legal documents and tax/accounting treatment have been reviewed by qualified professionals.
- Support and incident ownership are staffed for the public release.

An invite-only, non-self-service technical pilot may use a separately approved contract and manual invoicing process. That does not count as payment-system acceptance or public GA.

---

## 9. Re-audit addendum — 26 December 2026

This is a source-and-GitHub-state recheck, not a substitute for executing the full Test Execution Runbook. It updates the December 14 planning snapshot only where the exact evidence below is available.

### 9.1 Candidate and CI snapshot

- The main branch was observed at 1f3b31f158abef29e2a0ea2b3198d86c29e3c748 on 26 December 2026.
- The GitHub push workflows associated with that exact main commit returned success for Workflo QA, Security Scan, workflo CLI, linux-gate, Architecture Review, Worker Engine CI, CD and CI.
- This is a CI result only. It does not establish that the deployed production topology, KVM fleet, signer custody, restore process or public-beta scope has passed.
- PR #167 (release/mvp-day2-cutline) is still open and draft at the observed branch head 07c4598bb920465ddd93bec67785762eb18d0e07. Its PR description still lists the two-physical-host failover, three consecutive lease-expiry recoveries, hard-restart persistence, tamper/concurrent-claim and other qualification checks as required before merge. Do not infer completion from PR comments that refer to a different candidate SHA.
- PR #161 (planner credential/gateway privacy) is open and unmerged at the observed head 9391dd7193ab1a6166c5dabb9e67c6ab21f645c0. Its privacy improvements must not be treated as part of main until merged and revalidated.

### 9.2 Rechecked implementation strengths

- The control plane has a fail-closed production startup guard for JWT strength, RLS enablement, credential encryption availability, durable dispatcher mode, idempotency keys, assignment signing material, login-proxy keys/peers and shared Redis configuration.
- PostgreSQL startup verification checks that the runtime role is not superuser/BYPASSRLS, is not the owner of protected tables, and that required RLS/FORCE-RLS tables and policies exist.
- The shared schema contains canonical receipt v5 / DSSE contracts; production trust still requires separate key custody and independent evidence validation.
- The current CI result is green on main, but the complete release gates remain platform- and environment-specific.

### 9.3 Rechecked blockers and limits

| Area | Current observation | Release disposition |
|---|---|---|
| Hostile dependency preparation | packages/sandbox-runtime/src/sandbox_runtime/deps.py on main still called host-side pip install and npm ci without disabling lifecycle scripts. This branch changes pip to binary-wheel-only download and npm to --ignore-scripts, and binds cache file names into its digest. | Critical mitigation proposed on security/host-safe-dependency-prefetch-20261226; must pass its tests and review. This does not yet implement a complete isolated dependency-build stage. |
| Test-result truth | The generic sandbox test path reads pytest-report.json from a guest-writable artifact bind. A guest-produced report is not independent proof of the tests that actually ran. | Open critical trust-boundary work. A signature over this report does not make its contents true. |
| Zero-test / malformed-result semantics | The current test-result parser initializes counts to zero and must be checked end-to-end for every missing, empty, malformed, timed-out and interrupted report. | No QA pass until an independent, valid report and required test-count invariants are demonstrated. |
| Runner failover | PR #167 is a draft candidate. Its PR description requires two physically separate hosts and distinct runner keys; the existing local graph journey is not that qualification. | Open; do not market same-machine workers as cross-host failover. |
| Receipt trust | Receipt v5 and DSSE structures exist. The local development receipt implementation explicitly uses a file-dev signer. | Production signer custody, trust-root publication/rotation/revocation and clean-machine offline verification remain open. |
| Key management | The control-plane envelope implementation in this build exposes StaticKEKProvider; availability_error rejects other KEK providers as unavailable. | No KMS/HSM-backed KEK is implemented in this build; static environment key is not a substitute for the planned production key service. |
| Infrastructure as code | infra/terraform/main.tf describes itself as a starter template. It currently sets RDS skip_final_snapshot = true and does not define the complete private network, security-group, backup/PITR, encryption, access-block and recovery topology required by Section 2. | Do not apply this file as production infrastructure. Complete and review an approved provider/region design first. |
| Local Compose | Root docker-compose.yml is a local dependency stack with static development credentials and host-published DB/Redis/MinIO ports. | Development only; never expose it as the production deployment topology. |
| Commercial launch | No billing/payment/subscription implementation was found in the current control-plane route/service tree during this recheck. | Not a technical-pilot blocker if explicitly out of scope and contracted separately; G15 is mandatory before paid self-service GA. |
| Legal/business operations | This recheck did not find an approved customer-facing Terms/Privacy/DPA/SLA and tax/accounting package tied to a chosen launch market. | Open for customer launch; obtain qualified review rather than treating engineering docs as legal approval. |
| Deployment and recovery | A deployable production topology, production-like API image boot, live restore, RPO/RTO rehearsal and monitored incident escalation were not exercised in this session. | Open; no deployment/operations gate is claimed accepted. |

### 9.4 Release decision

**Status remains NO-GO for production and public beta.** The current main CI pass is useful evidence, not a release authorization. PR #167 is a separate draft MVP cut-line, not a production release. The dependency-preparation change in this branch addresses one critical host-execution path only.

The next release work must remain ordered by trust impact:

1. Close host execution and dependency-preparation risks; test and review the generic test-result path so guest-controlled output cannot yield QA pass.
2. Close zero-test, malformed-report, timeout, cancellation and stale-result semantics with adversarial fixtures.
3. Complete the two-physical-host runner qualification and hard-restart / lease-expiry recovery.
4. Replace development/ephemeral signing with an approved production key service and independent offline verifier.
5. Qualify the strict Firecracker/KVM boundary on authorized physical infrastructure; Docker and bwrap remain development/CI evidence.
6. Complete real PostgreSQL tenant/RLS, production secret delivery, API-image deployment, private infrastructure, backup/restore, alerts and incident rehearsal.
7. Complete independent security/privacy review and approve the public-beta feature manifest.
8. Complete G15 before paid self-service GA.

Every subsequent status change must cite the exact candidate SHA, environment, command/workflow, pass/fail/skip/NOT_RUN counts, evidence digest and reviewer disposition. No checklist percentage overrides a failed mandatory gate.
