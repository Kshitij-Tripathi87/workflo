# Workflo Implementation Master Plan V2
**Document ID:** WF-ENG-PLAN-002  
**Version:** 2.0  
**Planning date:** 14 December 2026  
**Planning baseline:** Kshitij-Tripathi87/workflo at 5d40f7cc3b822db8101bf6d0ffa3d100ef0433bb  
**Branch context:** docs/workflo-a-z-product-plan-20261214, based on draft PR #131 head  
**Status:** Dependency-ordered target implementation plan; not implementation evidence  
**Companion documents:** WORKFLO-PRODUCT-SPEC-V1.md, WORKFLO-TEST-CASE-CATALOG-V1.md, WORKFLO-TEST-EXECUTION-RUNBOOK.md, ../release/WORKFLO-PRODUCTION-READINESS-AND-BETA-EXIT-PLAN.md

---

## 0. Executive direction

The engineering objective is one coherent Workflo product, not a set of screens or unrelated agent demos. The product must bind source or deployment identity to policy, workflow, execution/observation, evidence, decision and trust.

**Immediate outcome:** a repeatable real QA run on an authorized runner, with the same authoritative record visible through the shared Web App and the current Python CLI. The test must prove pass, fail and cancellation and produce evidence that binds to the exact source and attempt.

**Long-term outcome:** strict Firecracker/KVM execution assurance for non-production workloads; controlled read-only production verification; governed orchestration and specialist agents; verifiable evidence/receipts; Decision, Intelligence and Memory; enterprise identity, integrations, runner operations, packaging and recovery.

Do not represent the immediate pilot as completion of the long-term product. Six calendar days are an implementation/qualification target for the first vertical slice, not an unconditional promise that all strict production/enterprise gates can close in that period.

## 1. Baseline and current implementation truth

### 1.1 Source baseline

- Repository: Kshitij-Tripathi87/workflo.
- Inspected source head: 5d40f7cc3b822db8101bf6d0ffa3d100ef0433bb.
- PR #131: open, draft, unmerged; branch fix/day3-startup-qualification; base impl/day3-mission.
- PR #130: open, draft, unmerged; branch impl/day3-mission.
- PRs #126–#129 are also open draft milestones in the release/identity/runner/dashboard sequence. They are not interchangeable with the source head used for this plan.
- No merge, deployment, release or production change is authorized by this documentation task.

All implementation tasks must re-check their actual base SHA and status immediately before work. A previous test count or PR status is historical until rerun against the exact task head.

### 1.2 Current known state

| Area | Current truth at this planning baseline | Required next proof |
|---|---|---|
| Shared Web App | Existing pages include Overview, Projects, Members, Runs, Audit and Settings. Workspace identity, project access, policy pinning, admission, run history and deterministic inspection are implemented in the active branch stack. | Real authorized runner execution; no inference that queued/admitted equals executed. |
| Control plane | FastAPI/PostgreSQL foundation, workspace APIs, durable dispatch/outbox, runner-control API and mission endpoints exist. | Container build/startup against real Postgres/Redis; production deployment topology; actual runner bridge and canonical lifecycle. |
| Dispatch/runner | /v2 control surface includes registration/enrollment, claim, heartbeat/events/artifacts, completion/failure/cancel/teardown concepts. Its assignment reports strict_eligible=false. | Real runner identity and claim/execute/complete loop; lease fencing and independent host enforcement. |
| Agent missions | One deterministic admission-consistency profile, one task and sequential development mission path; durable mission/task/activity persistence. | Bounded mission negatives, hard-crash recovery, artifact reconciliation, multiple approved specialist tasks later. Not application QA. |
| Docker executor | Docker-based development executor and tests exist. | Docker startup/real integration can qualify development path only. It cannot close production isolation. |
| Strict worker | Firecracker/KVM host foundation and integration tests exist in worker/. | Real authorized KVM Gate B: boot, source, workload, limits, egress, crash and independent teardown. |
| Python CLI | Existing usable CLI path and local/development functions. | Rehearse authenticated full source-to-result journey against real fixture; match Web App run record. |
| Native Go CLI | Accepted target under ADR-0024; current run/dispatch parity is not yet qualified. | Incrementally implement canonical client features after shared contract is stable. Do not create a second API/lifecycle. |
| Desktop | Separate Windows/macOS local manifest-verification preview exists on its own draft PR #125 stack. | Owner acceptance, signing/notarization and provenance; do not describe it as app-test sandbox execution. |
| Decision Engine | Owner-reported complete. | Reconcile its implementation with canonical evidence and outcome contracts; retain and test, do not rebuild without a failing requirement. |
| Intelligence | Owner-reported complete. | Reconcile data lineage, freshness and explanations against authoritative runs/evidence; retain and test. |
| Memory | Target product feature. | Define contract, provenance, scopes, permission, retention and retrieval before implementation. |
| Production environment assurance | Target scope, not a qualified end-to-end surface. | Environment identity, signed deployment events and read-only verification workflow with safety controls. |

### 1.3 Status vocabulary

Use these statuses in issues, PRs and evidence:

- NOT_STARTED: no implementation.
- IMPLEMENTED_UNVERIFIED: code exists, acceptance has not been run.
- MOCK_TESTED: mocks/fakes only.
- LOCAL_INTEGRATION_TESTED: real local services, but no real platform boundary.
- PLATFORM_INTEGRATION_TESTED: actual platform/hypervisor/runner used.
- OFFLINE_VERIFIED: independent process/machine verifier accepted the package offline.
- ACCEPTED: required evidence reviewed and accepted by the designated authority.
- BLOCKED: a named prerequisite is unavailable.
- NOT_APPLICABLE: requirement does not apply to this profile, with rationale.

PASS, FAIL, BLOCKED, NOT_RUN and SKIPPED are separate run results. SKIPPED/NOT_RUN never satisfy a mandatory gate.

## 2. Non-negotiable architecture rules

1. One canonical Python-authored contract home in packages/workflo-schema, with generated JSON Schema and validated TypeScript mirrors. Do not let each client invent a run schema.
2. FastAPI/PostgreSQL remains the control plane. The CLI and dashboard are clients; they do not execute source code.
3. Customer-controlled runner is the execution authority. It validates assignment, source, runtime and limits.
4. ADR-0022 controls production execution: fresh Firecracker/KVM microVM per attempt, no fallback. Docker and namespace/bwrap are development/CI only.
5. Production observation is a separate profile class and must be read-only by default. Do not reuse non-production test execution against a production endpoint.
6. Product lifecycle is authoritative and state transitions are owned by admission/orchestrator/user/host as specified. Guest and agent outputs are observations.
7. Store Execution, QA and Trust as separate dimensions. No one green flag.
8. Evidence is append-only, bounded and digest-addressed. Sign only after validation and independent teardown verification.
9. Agent profiles, tools, DAGs and grants are registered, immutable/versioned and least-privilege. No arbitrary shell or dynamic plugin admission.
10. Orchestrator-mediated agent messages only. Durable typed messages; no direct ungoverned agent channel.
11. Memory and Intelligence are context and analysis, never permission sources or policy mutators.
12. Source, secrets and credentials remain customer-controlled by default. Hosted inference is metadata-only under explicit project and per-run consent, using an allowlist.
13. Tenant isolation is enforced server-side and in real PostgreSQL RLS with least-privilege roles. UI filtering is not a boundary.
14. Never extend legacy/adjacent Cortex paths for Workflo features. Respect PRODUCT_BOUNDARIES.md; do not add features to backend/, frontend/ or the deprecated packages/sandbox path.
15. Do not merge main, deploy, publish installers or change production credentials without explicit release authorization.

## 3. System architecture and ownership

| Plane | Canonical code areas | Owns | Must not own |
|---|---|---|---|
| Client | apps/workflo-cli (current Python), apps/workflo-cli-go (native target), apps/dashboard, separate desktop preview | UX, auth client, submission, status, cancellation, evidence navigation, offline verify | Execution authority, policy override, trust decision |
| Contracts | packages/workflo-schema; packages/contracts validated mirror | RunSpec, policy, lifecycle, workflow, agent, runner, evidence, receipt and decision schemas | Independent alternate source of truth |
| Control plane | apps/control-plane | Identity, tenancy, project/policy, admission, durable dispatch, runner identity, events, artifact authorization, audit, decision persistence | Source execution, host shell, guest control without typed protocol |
| Scheduler/orchestrator | existing control-plane services plus worker-engine mission supervisor | durable DAG/task lifecycle, scheduling, budgets, retries, cancellation, handoffs | Policy invention, arbitrary tool execution |
| Runner/host | worker/ | identity, eligibility, resource reservation, Firecracker lifecycle, network enforcement, guest channel, host evidence, teardown | Agent reasoning, unrestricted remote shell |
| Guest | apps/worker-engine and pinned guest image | source build/test/probe tasks, bounded agent roles, structured report | Host trust decision, signer access, policy expansion |
| Development execution | apps/sandbox-executor, packages/sandbox-runtime, supervisor/ | Local/CI development and regression harness | Strict production execution label |
| Evidence/verifier | packages/workflo-schema, packages/sandbox-isolation, runner host and verifier paths | manifest, event chain, receipt validation, signature verification, offline trust | Trust based only on a guest-generated report |
| Production observation | new bounded adapters in existing worker/control-plane boundaries | safe read-only signals from registered production environments | Arbitrary write probes, shell, unbounded data export |
| Ops | deployment/workflows/observability and runbooks | health, recovery, backup, alerting, upgrades | Silent data deletion or trust-state reset |

## 4. Data model and canonical contract work

Freeze or explicitly version these objects before feature implementation:

1. Organization, User, Membership, Invitation, Session.
2. Project, RepositoryBinding, SourceSnapshot, GitProviderInstallation.
3. Environment, EnvironmentIdentity, Deployment, ObservationSource.
4. VerificationPolicy, PolicyVersion, PolicyDigest, PolicyApproval.
5. WorkflowDefinition, WorkflowVersion, WorkflowTrigger, WorkflowNode, WorkflowEdge, WorkflowRunBinding.
6. Run, RunAttempt, RunEvent, LifecycleTransition, CancellationRequest.
7. Runner, RunnerKey, RunnerPool, RunnerCapability, RunnerLease, RunnerAssignment.
8. SandboxIdentity, RuntimeManifest, GuestProtocolFrame, ResourceUsage, TeardownRecord.
9. TestProfile, TestStage, TestCaseResult, TestReport, ProbeResult.
10. AgentProfile, AgentRegistrySnapshot, Mission, Plan, Task, CapabilityGrant, ToolDefinition, AgentMessage, AgentActivity.
11. EvidenceArtifact, EvidenceManifest, EvidenceChainEntry, Receipt, TrustAnchor, VerificationResult.
12. Finding, FindingDisposition, DecisionRuleSet, DecisionEvaluation, Approval.
13. IntelligenceMetric, Anomaly, Recommendation.
14. MemoryRecord, MemorySourceRef, MemoryScope, MemoryLifecycle.
15. Budget, Reservation, UsageRecord, Quota, BillingExport.
16. Integration, CredentialReference, WebhookSubscription, WebhookDelivery, Notification.
17. AuditEvent, OperationalIncident, ReleaseRecord.

Every persisted object must have tenant/project/environment scope where relevant, immutable identity, created/updated semantics, and explicit retention rules. Secret values are never stored in ordinary JSON models, API responses, receipts or test evidence.

Contract gates:
- Strict schema validation with unknown-field rejection on security-critical wire contracts.
- Explicit schema/API/receipt versioning.
- Canonical JSON and digest golden vectors.
- Python-to-TypeScript schema parity tests.
- Backward-compatible read path for legacy receipt versions.
- Migration tests from previous database revision and clean bootstrap.
- Idempotency keys are scoped by principal + project + operation.
- Every request carries correlation and idempotency metadata where the operation has side effects.

## 5. Dependency-ordered implementation phases

Phases are sequential where contracts and trust boundaries require it. Parallelize only independent documentation/UI work; one active production-code writer remains the repository operating rule.

### P0 — Re-baseline and engineering hygiene
**Outcome:** every task starts from a clean, identified source and an accurate capability map.

Work:
- Recheck open PR stack and dependency ancestry.
- Confirm each active path under PRODUCT_BOUNDARIES.md.
- Record exact baseline SHAs, Python/Go/Node/PostgreSQL/Docker/KVM availability.
- Map each feature F-01–F-22 to code, tests, owner and maturity.
- Inventory every existing workflow and required check; expose skipped/missing test infrastructure.
- Keep current worktree and previous PR evidence untouched.
- Create per-work-package allowlisted path and test contract.

Exit:
- Baseline report includes exact source SHA, clean/dirty state, environment capabilities, open PR dependency graph and no guessed test count.
- Every implementation task has a unique ID, base SHA, allowed paths, dependencies, test set, evidence path and stop conditions.

### P1 — Canonical contracts, policy and lifecycle
**Outcome:** clients, control plane, runner and verifier agree on one run truth.

Work packages:
- P1.1 Reconcile proposed lifecycle ADR-0017 with current dispatch/API projections; document exact mapping and compatibility. Do not silently rewrite wire states.
- P1.2 Freeze schema ownership and cross-language generated contract process.
- P1.3 Define environment/source/run identity, workflow version and policy digest binding.
- P1.4 Define event sequencing, idempotency, attempt fencing and cancellation transitions.
- P1.5 Define separate execution, QA and trust components.
- P1.6 Define agent task/message/receipt/evidence fields and immutable snapshots.
- P1.7 Add golden fixtures and schema compatibility tests.

Primary paths:
- packages/workflo-schema/src/workflo_schema/contracts/
- packages/workflo-schema/schemas/
- packages/workflo-schema/scripts/export_schemas.py
- packages/contracts/
- docs/adr/ and docs/pilot/contracts/

Tests:
- CON-001..CON-020, RUN-001..RUN-015, EVD-001..EVD-010.

Exit:
- Golden vectors match Python and TypeScript.
- Unknown/invalid transitions fail.
- Existing clients remain compatible or an explicit migration is accepted.
- No implementation relies on an undocumented field.

### P2 — Identity, tenancy and project foundation
**Outcome:** secure multi-user control-plane substrate.

Work:
- P2.1 Account/session/auth lifecycle.
- P2.2 Organizations and five role permission matrix.
- P2.3 Invitations, project membership and access revocation.
- P2.4 PostgreSQL RLS on every tenant-scoped table, including background and artifact access.
- P2.5 Non-owner, non-superuser, NOBYPASSRLS runtime role tests.
- P2.6 Rate limits, session expiry, revocation and audit.
- P2.7 Cross-tenant export/download/event-stream denial.

Paths:
- apps/control-plane/app/api/v1/auth.py
- apps/control-plane/app/api/v1/orgs.py
- apps/control-plane/app/api/v1/workspaces.py
- apps/control-plane/app/db/
- apps/control-plane/tests/test_auth.py
- apps/control-plane/tests/test_rls.py
- apps/control-plane/tests/test_postgres_rls_integration.py
- apps/dashboard/app/

Exit:
- Real PostgreSQL RLS suite passes against runtime roles.
- All roles have tested positive and negative permissions.
- Membership revocation invalidates access across API, browser and artifacts.

### P3 — Project, source acquisition and connector foundation
**Outcome:** run has a reproducible source/deployment identity.

Work:
- P3.1 Project lifecycle and repository binding.
- P3.2 GitHub App installation, least-privilege repository selection and token brokering.
- P3.3 Full SHA resolution and source snapshot digest.
- P3.4 Local source selection and dirty-tree policy.
- P3.5 Submodule/LFS policy, symlink/path/archive/size limits.
- P3.6 Source acquisition on customer runner, not control-plane web server.
- P3.7 Source provenance and acquisition event.
- P3.8 Connector token expiry/revocation/replay handling.

Paths:
- apps/control-plane/app/api/oauth.py
- apps/control-plane/app/api/v1/
- apps/workflo-cli/
- apps/workflo-cli-go/
- worker/
- packages/workflo-schema/

Exit:
- Source fixture tests prove exact tree/commit identity.
- Private repository scope and token isolation are proven.
- No source or credential leaks to control plane logs, guest env or evidence.

### P4 — Durable run admission, scheduler and runner protocol
**Outcome:** an admitted run survives process restart and is claimed exactly once by a suitable runner.

Work:
- P4.1 Run admission + attempt + outbox atomic transaction.
- P4.2 Idempotent replay; same key/same body returns same run, same key/different body conflicts.
- P4.3 Runner registration, one-time enrollment, public key and revocation.
- P4.4 Runner capability report and independently evaluated strict eligibility.
- P4.5 Pool selection by policy/runtime/image/architecture/capacity.
- P4.6 Claim, lease expiry, heartbeat and fencing generation.
- P4.7 Progress/event/artifact protocol and request signing.
- P4.8 Cancellation request, stop acknowledgement and teardown state.
- P4.9 Runner drain and graceful upgrade.
- P4.10 Scheduler recovery, expired lease handling and dead-letter/manual reconciliation.

Paths:
- apps/control-plane/app/api/dispatch.py
- apps/control-plane/app/services/dispatch_service.py
- apps/control-plane/app/db/durable.py
- apps/control-plane/app/db/migrations/
- apps/control-plane/tests/test_durable_dispatch.py
- apps/control-plane/tests/test_runner_control.py
- packages/workflo-schema/src/workflo_schema/contracts/dispatch.py
- worker/

Exit:
- Real Postgres integration proves atomic admission, replay, concurrency, lease expiry and restart.
- Revoked, stale and wrong-pool runners cannot claim or mutate an attempt.
- Queue does not become a pass without execution and evidence.

### P5 — Strict Firecracker/KVM host and guest boundary
**Outcome:** real strict production execution boundary is implemented and Gate B is accepted.

Work:
- P5.1 Authorized Linux x86_64 KVM host preflight.
- P5.2 Pin Firecracker/jailer/kernel/rootfs/guest image by trusted digest and provenance.
- P5.3 Fresh VM and ephemeral disk per attempt.
- P5.4 Narrow typed host API; no generic command or Docker socket.
- P5.5 Host-side CPU/memory/PID/disk/time/process limits.
- P5.6 Network namespace/firewall, egress default deny, metadata/private/link-local block.
- P5.7 Guest boot and authenticated supervisor handshake.
- P5.8 Attempt-bound vsock protocol; size, sequence, replay and unknown-operation controls.
- P5.9 Guest capability channel; no host secrets or unnecessary credentials.
- P5.10 Guest crash, host/VMM crash, cancellation and force termination.
- P5.11 Independent host inventory and teardown verifier.
- P5.12 Gate B adversarial matrix and independent evidence review.

Primary paths:
- worker/src/workflo_worker_host/
- worker/tests/
- worker/tests/integration/test_kvm_boot.py
- apps/worker-engine/
- packages/sandbox-runtime/ (development profile only; do not promote)
- docs/pilot/KVM-TEST-HOST-REQUIREMENTS.md
- docs/implementation/PHASE_B_MICROVM_WORKER_GATE_B_PLAN.md

Exit:
- Real KVM platform evidence is retained for boot, safe fixture execution, boundary negatives, egress, resource limits, crash and teardown.
- No fallback to Docker/bwrap on any strict production request.
- If authorized KVM is unavailable, P5 remains BLOCKED; mocks do not close it.

### P6 — Deterministic execution profiles and application QA
**Outcome:** one approved profile executes the exact source and produces correct structured QA results.

Work:
- P6.1 Define signed/pinned profile manifest, toolchain and allowed argv.
- P6.2 Host safely acquires immutable source snapshot.
- P6.3 Guest materializes read-only source and separate scratch.
- P6.4 Dependency preparation is separately networked, bounded and reported.
- P6.5 Initial supported profile: Python + pytest; exact interpreter and tool versions pinned.
- P6.6 Structured JUnit/test result validation.
- P6.7 Distinguish test fail from infrastructure fail, no tests, invalid report, timeout and cancellation.
- P6.8 Capture bounded logs and approved artifact references.
- P6.9 Add app start/readiness and API/browser probe profiles only behind explicit policy.
- P6.10 Expand Node, Go and Java one profile at a time after each passes full platform and security acceptance.

Paths:
- apps/worker-engine/
- worker/
- apps/sandbox-executor/ (dev-only implementation/contract tests)
- packages/workflo-schema/
- fixture repos under tests/ or approved fixture locations.

Exit:
- Fixture pass, deterministic fail, no-tests, dependency failure, malformed XML, timeout and cancellation map to correct independent outcomes.
- A QA fail remains a completed execution when execution itself completed.
- Source SHA and evidence manifest match.

### P7 — Evidence, receipts and independent verification
**Outcome:** the system proves what it can claim and rejects incomplete/tampered evidence.

Work:
- P7.1 Evidence manifest schema and producer classification.
- P7.2 Append-only event/evidence chain with canonical digests.
- P7.3 Host-measured vs guest-claimed evidence distinction.
- P7.4 Bounded artifact service and atomic publication/recovery.
- P7.5 Teardown record generated and independently checked by host.
- P7.6 Receipt v5 validation-before-signing.
- P7.7 Signer isolation, key identity, key rotation and revocation.
- P7.8 Bind source, policy, workflow, profile, runtime, runner, attempt, results and evidence.
- P7.9 Offline verifier and trust-anchor distribution.
- P7.10 Legacy receipt v1–v4 read/verify regression.

Paths:
- packages/workflo-schema/src/workflo_schema/contracts/
- packages/workflo-schema/src/workflo_schema/sandbox.py
- packages/sandbox-isolation/
- backend/ is not a Workflo implementation target; inspect PRODUCT_BOUNDARIES.md before touching any notary/verifier legacy path.
- apps/control-plane/app/api/v1/artifacts.py
- scripts/release/verify_receipt_bundle.py
- apps/workflo-cli/

Exit:
- Clean fixture verifies offline on independent process.
- Wrong key, revoked key, changed payload/artifact, missing teardown/evidence, wrong source/policy and unsupported schema all reject.
- No signer access from guest/agent/client.
- Receipt not issued for cleanup incomplete or invalid evidence.

### P8 — Workflow engine and specialist agent orchestration
**Outcome:** bounded, durable, multi-step workflows built on the same run/attempt authority.

Work:
- P8.1 Workflow schema, versioning, typed node catalogue and DAG validation.
- P8.2 Deterministic compiler and scheduler.
- P8.3 Agent registry snapshots and immutable profiles.
- P8.4 Task-specific signed grants and ToolGateway enforcement at every call.
- P8.5 Typed tool definitions, input/output schema validation and denial reasons.
- P8.6 Durable task/message/event state.
- P8.7 Orchestrator-mediated agent-to-agent handoff and correlation.
- P8.8 Human approval steps with expiry and immutable disposition.
- P8.9 Cancellation, deadlines, retries and aggregate budget accounting.
- P8.10 Restart/hard-crash recovery and orphan task reconciliation.
- P8.11 Specialist workflows: planning proposal, test design, application exploration, security checks, failure analysis, evidence review and reporting.
- P8.12 Only then consider bounded parallelism; default one until measured.

Paths:
- packages/workflo-schema/src/workflo_schema/contracts/agentic.py
- apps/worker-engine/src/workflo_worker/mission/
- apps/worker-engine/src/workflo_worker/agent_runner.py
- apps/worker-engine/src/workflo_worker/agent_tools.py
- apps/control-plane/app/api/v2_missions.py
- apps/control-plane/app/services/agent_mission_service.py
- apps/control-plane/tests/test_agent_missions.py
- apps/worker-engine/tests/test_mission.py
- apps/worker-engine/tests/test_agent_tools.py

Exit:
- No arbitrary command/tool/plugin.
- Invalid profile/grant/message/plan/budget/recipient rejected.
- Agent output cannot alter product lifecycle, QA, Trust, policy or receipt.
- Restart/replay produces no duplicate task side effect.

### P9 — Decision Engine and Intelligence integration
**Outcome:** the reported-complete Decision and Intelligence features become backed by canonical evidence.

Work:
- P9.1 Audit existing implementation and data sources.
- P9.2 Connect Decision inputs to policy digest, workflow digest, execution/QA/trust components, findings and evidence manifest.
- P9.3 Define deterministic hard-gate versus advisory rules and review requirements.
- P9.4 Add decision explanation and immutable history.
- P9.5 Add trend aggregation for runs, tests, environments, findings, cost, duration and runner health.
- P9.6 Add anomaly/recommendation evidence, time window, confidence and data coverage.
- P9.7 Validate all metrics against canonical run/evidence records.
- P9.8 Prevent recommendations from mutating policy or production action.

Exit:
- Same versioned inputs produce same deterministic decision.
- Incomplete or stale data cannot produce allow/pass.
- Intelligence aggregates deduplicated canonical facts and identifies freshness gaps.

### P10 — Scoped Memory
**Outcome:** useful cross-run context without cross-tenant leakage or hidden authority.

Work:
- P10.1 Agree memory record schema, source references and lifecycle.
- P10.2 Define organization/project/workflow/profile/run scopes and read/write permissions.
- P10.3 Add secret/PII filtering and no-credential storage policy.
- P10.4 Retrieval authorization before embedding/ranking.
- P10.5 Store explicit memory proposals and human promotion for durable cross-run facts.
- P10.6 Expiry, correction, conflict, revocation and deletion.
- P10.7 Audit memory read/write/export.
- P10.8 Relevance, stale-memory and adversarial-content tests.

Exit:
- Cross-tenant and cross-project retrieval tests deny.
- Every returned fact has provenance, owner, scope and freshness.
- Memory cannot override a policy or change a result.

### P11 — Environment assurance in non-production and production
**Outcome:** Workflo handles change execution in non-production and safe runtime verification after deployment.

Work:
- P11.1 Environment registry and identity binding.
- P11.2 Environment-specific immutable policies and runner/source bindings.
- P11.3 CI/preview/staging execution profiles using strict sandbox for production-qualified runs.
- P11.4 Signed deployment event intake and replay protection.
- P11.5 Production read-only probe catalogue: health, synthetic transactions, approved API checks, telemetry and rollout state.
- P11.6 Production target allowlists, rate ceilings, time windows, kill switch and approvals.
- P11.7 Deployment-to-source-to-run correlation.
- P11.8 Stale-signal, partial telemetry, maintenance and incident handling.
- P11.9 Environment comparison and drift analysis.
- P11.10 Explicitly defer autonomous production mutation, rollback or deployment unless a separately approved product capability and safety case are created.

Exit:
- Production profile cannot run an arbitrary source test or mutating tool.
- Valid deployment observation binds to environment/deployment identity.
- Missing/stale source signal yields inconclusive.
- Environment data and historical evidence remain tenant isolated.

### P12 — Web App IA and user experience
**Outcome:** one clear interface for all accepted platform functionality, with no fabricated states.

Build after the corresponding API contracts are accepted.

Work:
- P12.1 Overview dashboard with environment/project/run health, budget, runner capacity, pending approvals and actionable exceptions.
- P12.2 Projects and repository configuration.
- P12.3 Environments and deployment verification.
- P12.4 Workflow Builder and template library.
- P12.5 Workflow Agent Builder and profile registry.
- P12.6 Agents and activity/task inspection.
- P12.7 Runs & Executions: list, filter, timeline, attempt comparison, status, cancellation and evidence.
- P12.8 Sandboxing/Verification: policy, runtime, resource, network, guest lifecycle and teardown proof.
- P12.9 Decision: evaluation, evidence-linked rationale, review and approval.
- P12.10 Intelligence: trends, anomalies, quality and spend.
- P12.11 Memory: records, source, scope, freshness, confirm/correct/delete.
- P12.12 Runner pools, enrollment, eligibility, capacity, drain, revoke.
- P12.13 Budget and usage.
- P12.14 Audit and settings.
- P12.15 Empty/error/loading/stale/permission-denied states, responsive and accessibility.
- P12.16 Event streaming cursor, reconnect, ordering and deduplication.

Exit:
- Every screen is backed by real API data and authorization.
- Browser acceptance covers each route and key mutation.
- No page implies trust without verifier response.

### P13 — CLI, desktop and distribution
**Outcome:** native client and optional desktop experience use the same contracts and backend.

Work:
- P13.1 Continue Python CLI for the near-term pilot; maintain existing commands.
- P13.2 Native Go CLI implements version, doctor, auth, workspace/project, source, policy, workflow, run, status, logs, cancel, evidence, verify, runner and usage in dependency order.
- P13.3 Shared contract fixtures and exit-code mapping.
- P13.4 Auth tokens in OS credential store; strict redaction and safe fallback.
- P13.5 CLI JSON and interactive modes; CI-safe noninteractive mode.
- P13.6 Cross-platform build/test for Linux/macOS/Windows.
- P13.7 Desktop preview owner acceptance; ensure it is not conflated with sandbox execution.
- P13.8 Code signing, notarization, checksums, SBOM and provenance.
- P13.9 Upgrade, rollback, uninstall and reinstall tests.

Exit:
- Go CLI and Web App return same run/evidence state.
- No command is advertised without working implementation.
- Clean install and offline verify pass on supported OS matrix.

### P14 — Integrations
**Outcome:** external systems can trigger and consume Workflo without bypassing the control plane.

Work:
- P14.1 GitHub App connect/repository selection/source acquisition.
- P14.2 PR checks and status publishing.
- P14.3 GitHub Actions reusable action/client.
- P14.4 Deployment webhook integration.
- P14.5 Notification integration with redaction and opt-in.
- P14.6 Observability/incident read adapters.
- P14.7 Integration lifecycle: scopes, rotation, expiry, revocation, retries and audit.

Exit:
- Integration tests prove signatures, scope, replay, token expiry and revocation.
- No connector can directly mark run/QA/Trust successful.

### P15 — Budgets, metering and capacity economics
**Outcome:** budget enforcement is complete and can be reconciled.

Work:
- P15.1 Resource metering at runner and task boundaries.
- P15.2 Budget reservation and transactional decrement/reconciliation.
- P15.3 Per-org/project/environment/workflow/run caps.
- P15.4 Model token/cost caps only where optional inference is enabled.
- P15.5 Concurrency and queue backpressure.
- P15.6 Alert thresholds and export.
- P15.7 Usage reconciliation against runner/agent evidence.

Exit:
- Concurrent work cannot exceed hard ceilings.
- Replays/retries do not double reserve or evade budget.
- Budget exhaustion causes safe stop and teardown.

### P16 — Enterprise security, reliability and operational readiness
**Outcome:** production operations are supportable and independently reviewed.

Work:
- P16.1 Security threat model refresh and attack-surface inventory.
- P16.2 Independent review of auth/RLS, source custody, runner protocol, KVM, egress, agent grants, signer and receipt.
- P16.3 Dependency, SAST, SBOM, license and vulnerability controls.
- P16.4 Hard-crash recovery, orphan runner/sandbox/evidence reconciliation.
- P16.5 Backup, point-in-time restore, key recovery and tested rollback.
- P16.6 Metrics, logs, traces, alerts, operator runbooks and incident drills.
- P16.7 Capacity/load and abuse testing against measured baselines.
- P16.8 Data retention, export, deletion and legal hold.
- P16.9 RPO/RTO set by owner and verified via drills.
- P16.10 Close all critical/high findings; documented exceptions have owner, expiry and compensating control.

Exit:
- Independent review disposition accepted.
- Required security/platform tests are real, not skipped.
- Restore and incident drills meet approved targets.
- No unresolved critical/high release blockers.

### P17 — Release, deployment and pilot operations
**Outcome:** a signed, reproducible release candidate that can be deployed and supported.

Work:
- P17.1 Freeze source and dependency digests.
- P17.2 Build from clean release environment.
- P17.3 Re-run complete test matrix and compare against approved baselines.
- P17.4 Verify images, receipts, CLI installers and desktop packages.
- P17.5 Deploy to staging under explicit authorization.
- P17.6 Exercise restore, runner drain/revoke, rollback and incident procedures.
- P17.7 Owner and independent reviewers sign acceptance report.
- P17.8 Publish release only with explicit authorization.
- P17.9 Pilot onboarding, support playbook, feedback capture and rollback criteria.

Exit:
- All required gates ACCEPTED; no mandatory test NOT_RUN/SKIPPED.
- Exact artifact provenance and rollback path exist.
- Product claims match the tested evidence class.

## 6. Immediate vertical slice: first real QA pilot

This is the highest priority. It does not replace the full phases above.

### 6.1 Implementation days (target 3 days, conditional on authorized runner)

**Day 1 — contract and runner readiness**
- Freeze the minimal source/run/policy/result/evidence contract.
- Build and boot API image with real Postgres and Redis.
- Complete runner registration, enrollment, capability check, claim and heartbeat.
- Verify exact source SHA acquisition.
- Resolve failing gateway file-size and redirect-policy tests before broadening tools.

**Exit:** a real runner claims a valid admitted assignment, and all negative assignment tests reject. Container startup is retained and reproducible.

**Day 2 — sandbox execution**
- Connect runner to the approved executor path.
- Strict production-qualified test must use Firecracker/KVM. If only Docker is available, run development integration only and label it DEV_ONLY.
- Run a tiny Python fixture pass, deliberate test failure, timeout, dependency failure and cancellation.
- Capture JUnit, exit code, bounded logs, source/runtime/policy identity and artifact digests.
- Independently confirm cleanup before clean result.

**Exit:** pass and fail semantics correct; cancellation stops workload; teardown record exists. No Docker result closes Gate B.

**Day 3 — dual client workflow**
- Python CLI submits and polls the shared API.
- Web App displays that same run/attempt; cancellation from one surface is visible in the other.
- Repeat submission with same idempotency key and verify one run.
- Add evidence detail/export and truthful incomplete-state UI.
- Save a clean acceptance packet.

**Exit:** exact same run ID, attempt ID, source SHA, policy digest, execution/QA/trust results and evidence digests in both clients.

### 6.2 Qualification days (target 3 days)

**Day 4:** functional end-to-end pass/fail/cancel plus source and outcome assertions.  
**Day 5:** fault injection for lease loss, timeout, stale runner, duplicate submit, API restart, runner restart, evidence write interruption, tamper, cross-tenant denial and teardown failure.  
**Day 6:** clean environment replay, independent security review, offline receipt verification if the trusted signer path is available, evidence completeness check and explicit Go/No-Go.

If host prerequisites or signing authority are unavailable, mark those gates BLOCKED. Continue all independent work. Do not substitute mocks.

## 7. File/package ownership and work-package format

One active implementation writer owns production changes. Each work package is one focused PR or a clearly isolated commit series.

Every work package must include:

- ID and title.
- Parent phase and requirement IDs F-xx/NFR-xx.
- Exact base SHA and branch.
- Path allowlist; forbidden paths.
- Current behaviour and failing/red test.
- Schema/API/data migration impact.
- Security and privacy impact.
- Exact command list.
- Positive, negative, boundary, concurrency and failure cases.
- Evidence directory and artifact naming.
- Pass/fail/blocked/not-run/skipped totals.
- Reviewer disposition and acceptance owner.
- Rollback/compatibility plan.

Do not combine unrelated security, UI and runner changes into one enormous PR. Do not rename or migrate major source directories as cleanup.

## 8. Pull request and branch strategy

1. Keep the current chained PR stack intact.
2. Create task branches from the verified dependency head, not from an assumed main.
3. Each PR states the exact source head and whether the task depends on an unmerged PR.
4. Avoid parallel production writers.
5. CI must run against the exact PR head.
6. A docs-only plan PR does not imply code changed or any test ran.
7. Merge/deploy/release remain separate owner-authorized actions.

## 9. Definition of done by level

| Level | Meaning | Minimum proof |
|---|---|---|
| Feature implemented | Code and schema exist | Unit/contract tests and code review |
| Feature integrated | Real service/client path connected | Service integration and end-to-end tests |
| Feature qualified | Relevant real platform and failure cases pass | Platform/adversarial evidence |
| Feature trusted | Evidence/receipt and teardown independently verify | Offline verifier and independent review |
| Feature released | Build/install/deploy/recovery accepted | Release matrix, provenance, rollback and owner authorization |

## 10. Release gates

- G0 Scope and contracts: requirement catalogue, owner decisions, compatibility and baseline SHA.
- G1 Identity and tenancy: real PostgreSQL RLS, role matrix, membership/session revocation.
- G2 Source and policy: exact source identity, immutable policy and connector scope.
- G3 Runner: enrollment, claim, lease, heartbeat, capacity, revoke and restart.
- G4 Strict isolation: real Firecracker/KVM Gate B; no fallback.
- G5 Execution: deterministic profile, structured outcomes, pass/fail/timeout/cancel.
- G6 Evidence and receipt: artifact completeness, digest chain, signer isolation, offline verification.
- G7 Orchestration and agents: grants, plans, messages, budget and restart safety.
- G8 Production verification: environment identity, signed deployment trigger, read-only checks and safe kill switch.
- G9 Product clients: Web/CLI same run state, accessible UI, clean install and stable exit codes.
- G10 Operations: backups, restore, alerts, runner recovery and rollback.
- G11 Security review: independent findings disposition; no unresolved critical/high issues.
- G12 Release authorization: owner acceptance and explicit publication/deployment authorization.

No aggregate score may hide a blocked mandatory gate.

## 11. Risks and dependencies

| Risk / dependency | Impact | Mitigation / rule |
|---|---|---|
| No authorized KVM host | Strict production gate cannot close | Reserve host and owner access; continue local tests but leave Gate B BLOCKED |
| Docker image not built/booted | API startup and worker imports unqualified | Build on an available Docker host against real services before execution integration |
| Runner protocol and sandbox executor not integrated | Admitted runs remain queued or fake-completed | Build one real claim-to-execute-to-teardown vertical path; no UI-only success |
| Proposed ADRs/contracts differ from current API | Client and service drift | Reconcile and version contracts before code; no silent field additions |
| Signer custody unavailable | Trusted receipt blocked | Keep evidence unsigned/development-classified; do not invent signer identity |
| Current dashboard is a small workspace shell | Full product IA delayed | First complete execution and evidence UX; expand screens in P12 |
| Decision/Intelligence owner-reported complete | Duplicate implementation risk | Audit and test existing functionality, integrate only missing data bindings |
| Production observation could be mistaken for source QA | Safety and product-claim risk | Separate environment/profile/policy and result semantics |
| Budget/concurrency not reconciled | Overuse and unsafe scheduling | Transactional reservations and runner-side limits |
| Large historical repo with legacy code | Scope creep and regressions | Follow PRODUCT_BOUNDARIES.md and path allowlists |

## 12. Traceability and progress control

The product feature IDs F-01 through F-22 in the Product Spec map to phases P0–P17. Test cases in the Test Catalogue reference the same feature and non-functional requirement IDs. Test-execution records identify exact SHA and environment.

A work package cannot close by saying "implemented" or quoting a CI green badge. It closes only when:
- every linked mandatory test ran on the correct evidence class;
- failed tests were fixed and rerun;
- blocked tests have a named blocker and owner;
- artifacts are hashed;
- independent review is complete where required;
- product status documentation is updated to the exact resulting SHA.

