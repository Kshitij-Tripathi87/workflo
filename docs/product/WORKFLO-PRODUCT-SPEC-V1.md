# Workflo Product Requirements Specification
**Document ID:** WF-PROD-SPEC-001  
**Version:** 1.0  
**Planning baseline:** 14 December 2026  
**Repository baseline:** Kshitij-Tripathi87/workflo at 5d40f7cc3b822db8101bf6d0ffa3d100ef0433bb  
**Status:** Comprehensive product target and acceptance specification; not a claim of implementation completion  
**Companion documents:** WORKFLO-IMPLEMENTATION-PLAN-V2.md, WORKFLO-TEST-CASE-CATALOG-V1.md, WORKFLO-TEST-EXECUTION-RUNBOOK.md, ../release/WORKFLO-PRODUCTION-READINESS-AND-BETA-EXIT-PLAN.md

---

## 0. Purpose and authority

This document defines what Workflo is expected to become, what each product area must do, how the features interact, and what must be true before a feature is accepted. It is the product-level reference for implementation planning and test traceability.

It does not replace accepted architecture decisions or silently ratify proposed ADRs. Resolve conflicts in this order:

1. Product-owner decisions and explicit release authorizations.
2. Accepted ADRs, including ADR-0022 (Firecracker/KVM is the only strict production execution boundary) and ADR-0024 (native Go CLI and incremental runner migration).
3. PRODUCT_BOUNDARIES.md and docs/security-invariants.md.
4. Versioned contracts and current source code.
5. This product specification for target behaviour and scope.
6. Detailed historical blueprints and plans, used for traceability rather than as proof of current implementation.

**Important:** a product requirement is not an implementation fact. Every feature has a maturity state and must earn acceptance through the test catalogue and retained evidence.

## 1. Product definition

Workflo is a software execution, verification and assurance platform. It binds a software change or an operating application to an explicit policy, executes or observes the approved work in a controlled environment, collects independently checkable evidence, and produces a decision that can be explained and verified.

Workflo must support assurance in **both non-production and production environments**:

- **Non-production:** local development, ephemeral preview, CI, integration, QA and staging. Workflo may acquire a pinned source revision and execute approved build, test, browser, API, security and agent-assisted checks inside an isolated execution environment.
- **Production:** deployed applications and services. Workflo performs explicitly authorized, non-disruptive runtime and deployment verification, monitors approved signals, validates release evidence and evaluates policy. Production verification is not permission to run arbitrary test code, mutate production, or use production as a substitute for a sandbox.

The product is not merely an AI code reviewer, a CI status badge, a generic coding agent, a container wrapper, or a dashboard around test logs. The durable product value is the binding between **source or deployment identity, policy, execution, observations, evidence, decision and independently verifiable assurance**.

### 1.1 Primary product promise

For every accepted run, Workflo must answer:

1. What exact source revision or deployed artifact/environment was evaluated?
2. Who or what requested the evaluation, and under which project and authorization?
3. Which immutable policy, workflow, profiles, agents, tools and runtime were selected?
4. Which runner and execution boundary performed the work?
5. What actually executed, what did it observe, and what did it not test?
6. What was the Execution result?
7. What was the QA/verification result?
8. What is the independent Trust result?
9. Which evidence supports every material conclusion?
10. What decision followed, who approved it, and can the evidence be re-verified later?

### 1.2 Product outcome dimensions

These dimensions must never be collapsed into one green/red status.

| Dimension | Meaning | Required states / semantics |
|---|---|---|
| Execution | Did the requested operation reach a valid terminal state? | created, admitted, provisioning, acquiring source, preparing, executing, evaluating, collecting evidence, teardown, teardown verification, signing, completed; rejected, infrastructure_failed, execution_failed, teardown_failed, attestation_failed. Cancellation is recorded separately and still requires teardown. |
| QA / verification | What did the declared checks conclude? | pass, fail, warn, inconclusive, not_applicable, not_evaluated. |
| Trust | Can evidence integrity, signer identity and cleanup claims be verified? | verified_clean, verification_failed, cleanup_incomplete, unknown; evidence, teardown and receipt components remain independently visible. |

A completed execution may have QA fail. A passing test does not establish trust. A run cannot claim clean success when teardown is unverified. A skipped or unsupported check is not a pass.

Use the lifecycle authority and outcomes defined in ADR-0017 / canonical contracts. Where the current API has a reduced or legacy projection, show that limitation; do not silently map it to a stronger state.

## 2. Users, personas and authorization

### 2.1 Personas

| Persona | Primary jobs | Product capabilities |
|---|---|---|
| Organization Owner | Own account, organizations, billing limits, runner pools, security posture and release authority | Organization settings, membership, project ownership, budgets, policies, runner enrollment/revocation, audit and approvals |
| Admin | Operate organization and projects | Membership and project administration, policy management, integrations, runner pool configuration, audit |
| Engineering / QA Lead | Define verification standards and workflows | Workflow and profile configuration, policy proposals, run review, environment mapping, decision rules, evidence review |
| Developer | Verify changes and resolve failures | Project access, source selection, run submit/status/cancel, logs and authorized evidence |
| Reviewer / Security Reviewer | Review evidence and approve controlled decisions | Read-only run and artifact access, findings disposition, approval/rejection, offline verification |
| Platform / Runner Operator | Maintain execution infrastructure | Enroll, inspect, drain and revoke runners; inspect host health and capacity; no project data access outside assigned scopes |
| Agent / Automation Principal | Perform one bounded task | Only the registered profile, task scope, typed tools, capability grant, budget and expiry it was assigned |

### 2.2 Role model

The product must enforce authorization in the API and persistence layer. Hiding a button is not authorization.

| Role | Default authority |
|---|---|
| Owner | Full organization administration; project and runner ownership; policy approval; budget configuration; audit |
| Admin | Organization operations and project administration, subject to owner-only security and ownership actions where configured |
| Lead | Manage workflow and project verification configuration; review runs; request or approve decisions only where policy grants it |
| Developer | Read assigned projects, submit and cancel own runs, inspect permitted logs and evidence |
| Reviewer | Review run outcomes, findings, evidence and receipts; approve/reject assigned gates; no arbitrary source execution or policy mutation |
| Runner principal | Machine identity limited to its organization/project/pool, assignment, lease, event and evidence protocol |
| Agent principal | Task-level identity; never inherits human or runner authority |

The implementation must keep a permission matrix for every route and mutation. Deny by default. Re-check authorization on reads, downloads, event streams, exports, mutations and background jobs.

### 2.3 Identity and session requirements

- Individual authentication, account recovery and session expiry.
- Organization and project membership resolution from server authority.
- Invitation lifecycle: create, deliver, accept, expire, revoke and replay rejection.
- Session rotation/revocation and logout semantics.
- Machine authentication and key rotation for runners.
- Agent identity and capability grants separate from user tokens.
- Audit record for privileged and security-relevant changes.
- No credentials in URL, logs, screenshots, evidence, prompts or receipts.

## 3. Core user journeys

Every journey below needs an automated or reproducible acceptance path. A manually completed page without backend assertions is insufficient.

### UJ-01 — Create a workspace and project
1. User signs in and selects or creates an organization.
2. Owner/Admin creates a project.
3. User connects a repository or selects a local source mode.
4. Project receives an explicit environment classification and default verification policy.
5. User sees current setup readiness and missing prerequisites.

**Acceptance:** project and membership are persisted; tenant scope is enforced; no run or runner is created as a side effect of setup.

### UJ-02 — Configure verification
1. Lead/Admin selects a supported verification profile.
2. Policy editor shows source scope, environment, runtime class, resource limits, network, secrets, allowed agents/tools, budgets, evidence and retention.
3. Server validates policy and computes a canonical digest.
4. Authorized approver pins the immutable policy version.
5. Later changes create a new policy version; admitted runs retain their original policy digest.

**Acceptance:** invalid, overbroad or unauthorized policy is rejected; pinned policy is immutable for existing runs.

### UJ-03 — Verify a code change in non-production
1. Developer chooses a repository, full commit SHA and target non-production environment.
2. Workflo resolves a workflow and policy.
3. Control plane admits and idempotently dispatches a run.
4. Authorized runner provisions a fresh strict Firecracker/KVM guest for production-eligible execution.
5. Approved test stages execute.
6. Evidence is collected, host teardown independently verified, receipt validated/signed.
7. Web App and CLI show identical run/attempt/result/evidence references.

**Acceptance:** source, policy, runtime, outcome and teardown are bound; no false pass; repeated submission is idempotent.

### UJ-04 — Verify a production deployment
1. A deployment event or authorized operator identifies a deployed artifact, environment and release.
2. Workflo validates the event, environment identity, policy and integration signature.
3. A production-safe workflow performs approved read-only health, synthetic, configuration, API and telemetry checks.
4. Any action requiring mutation, write access or unsafe load is denied unless covered by a separately approved workflow and authorization.
5. Decision Engine evaluates evidence and policy.
6. The result is recorded with deployment, environment and observation identity.

**Acceptance:** production verification is non-disruptive by default; no arbitrary repo test or guest execution is run against production; missing telemetry yields inconclusive rather than pass.

### UJ-05 — Investigate a failed run
1. Reviewer opens run details and sees timeline, attempt history, failed checks and evidence.
2. User can compare the failed run with a prior run and identify changed source/policy/runtime.
3. Failure-analysis agent receives only the bounded evidence authorized by policy.
4. Agent returns a structured hypothesis with evidence references, confidence and limitations.
5. Human can accept, reject or convert the suggestion into a new authorized workflow/run.

**Acceptance:** agent suggestion cannot alter the run result, gate decision, source, policy or trust state.

### UJ-06 — Verify a receipt independently
1. User downloads receipt, evidence manifest, public key/trust bundle and required artifacts.
2. Offline verifier checks canonical bytes, digest chain, signature, signer trust, source/policy/runtime binding, evidence completeness and teardown.
3. UI/CLI reports each verification component separately.
4. Any altered artifact, wrong key, missing item or unsupported trust anchor is rejected.

**Acceptance:** verification works offline and differentiates signature validity from trust-anchor and evidence validity.

### UJ-07 — Operate runners and budgets
1. Owner/Admin registers a runner and one-time enrollment expires.
2. Runner proves its identity and reports capability.
3. Scheduler considers only eligible, healthy, authorized capacity.
4. Operator drains or revokes the runner.
5. Budget and quota controls prevent new work after the configured ceiling.

**Acceptance:** no stale, revoked or ineligible runner can claim work; capacity accounting is consistent under concurrency.

### UJ-08 — Learn across runs without weakening policy
1. Intelligence aggregates historical run and environment evidence.
2. It identifies trends, recurring regressions, flaky checks, deployment anomalies and cost/latency patterns.
3. Memory stores explicitly scoped, sourced and time-bounded facts.
4. Workflow owners review recommendations.
5. Policy changes are proposed separately and require ordinary approval.

**Acceptance:** intelligence and memory may inform recommendations but never silently alter policies, permissions, trust or past results.

## 4. Feature catalogue

Status key:
- **EXISTING FOUNDATION:** relevant code/contract exists; end-to-end behaviour is not implied.
- **PARTIAL / UNQUALIFIED:** some UI/API/runtime exists, but acceptance is incomplete.
- **OWNER-REPORTED COMPLETE:** owner says the feature is implemented; revalidate with tests before closing this plan.
- **PLANNED:** target functionality not yet established in the inspected product surface.
- **BLOCKED:** acceptance requires an external environment, authority or artifact.

### F-01 Identity, organizations and access
**Status:** PARTIAL / UNQUALIFIED.

Required features:
- F-01.1 Sign-in, sign-out, session expiry, renewal and revocation.
- F-01.2 Create organization; list and switch organizations without leaking cross-org data.
- F-01.3 Invite members with role, expiry, replay protection and revocation.
- F-01.4 Project membership and scoped permissions.
- F-01.5 Owner/Admin/Lead/Developer/Reviewer permission matrix.
- F-01.6 Runner and agent principals with independent machine/task scopes.
- F-01.7 Audit trail for sign-in security events, invitations, role changes, project grants, policy changes, runner lifecycle, approvals and exports.
- F-01.8 Future enterprise identity: OIDC/SAML SSO, SCIM lifecycle and group mapping; not required for the first functional pilot.

Acceptance:
- Every endpoint and object is authorized server-side.
- Tenant and project isolation is verified with real PostgreSQL roles/RLS.
- Revoked membership or session cannot continue using cached client state.
- Sensitive actions are auditable without recording credentials.

### F-02 Projects and source identity
**Status:** PARTIAL / UNQUALIFIED.

Required features:
- F-02.1 Create, view, edit, archive and delete projects subject to retention and ownership rules.
- F-02.2 Associate repository/provider identity and allowed branches.
- F-02.3 Resolve a branch/tag to a full immutable commit SHA before admission.
- F-02.4 Local checkout source mode with explicit dirty-tree policy.
- F-02.5 GitHub App installation and least-privilege repository selection; first provider.
- F-02.6 Validate submodule, Git LFS, symlink, archive, path and file-size policy.
- F-02.7 Keep source bytes on the customer-controlled runner by default; control plane stores source identity and metadata, not customer source.
- F-02.8 Source provenance includes repository, commit, tree/snapshot digest and acquisition method.
- F-02.9 PR checks and commit status publication only after scoped integration approval.

Acceptance:
- Moving branch after submission cannot change the run's source.
- A private repo outside installation scope is denied.
- An unauthorized or revoked GitHub installation cannot fetch.
- Uncommitted files are included, excluded or cause rejection according to explicit policy; never silently ignored.

### F-03 Environment registry and production/non-production coverage
**Status:** PLANNED; environment concepts and parts of policy exist, full product workflow not qualified.

Required features:
- F-03.1 Environment inventory: local, development, ephemeral preview, CI, integration, QA, staging, pre-production and production.
- F-03.2 Environment metadata: stable ID, project, owner, classification, region, deployment provider, endpoint references, runner pool, allowed workflow profiles and data classification.
- F-03.3 Environment lifecycle: draft, active, degraded, maintenance, disabled, retired.
- F-03.4 Environment bindings to immutable policies, secrets references, observability sources and integration identities.
- F-03.5 Deploy/release identity: artifact digest, version, commit SHA, deployment ID, release window and actor.
- F-03.6 Non-production change verification: source acquisition and sandbox test execution.
- F-03.7 Production runtime verification: health endpoints, synthetic transactions, read-only API checks, approved telemetry/log observations, rollout state and configuration drift.
- F-03.8 Production protections: read-only by default, explicit allowlists, request-rate limits, time windows, maintenance windows, kill switch and approval for any active probe with side effects.
- F-03.9 Environment comparison: compare deployed release with approved source, policy and last-known-good evidence.
- F-03.10 Continuous and scheduled verification; alerts for missed runs and stale signals.
- F-03.11 Production incidents: link observation, alert, deployment and verification runs without rewriting prior evidence.

Acceptance:
- A staging run cannot be misreported as production verification and vice versa.
- Production profile rejects source-execution and unsafe mutation operations.
- Environment deletion/archive preserves immutable historical evidence.
- Missing, stale or unauthenticated telemetry produces inconclusive or verification failure, never a pass.

### F-04 Policy and verification profiles
**Status:** PARTIAL / UNQUALIFIED; policy pinning and admission exist in the shared Web App path.

Required features:
- F-04.1 Policy schema and canonical digest.
- F-04.2 Immutable versioning; changes create a new digest and effective date.
- F-04.3 Environment-aware policy overlays with explicit inheritance rules; no hidden merge.
- F-04.4 Source controls: repository, branches, commit requirements, dirty tree, submodules/LFS.
- F-04.5 Runtime controls: strict backend required, image digest, runner pool, architecture, kernel/runtime allowlist.
- F-04.6 Resource ceilings: CPU, memory, disk, PIDs, wall time, log/artifact bytes, concurrent runs.
- F-04.7 Filesystem controls: read-only source, scratch, output allowlist, symlink/path policy.
- F-04.8 Network controls: default deny, explicit dependency-prep exception, egress proxy and destination policy.
- F-04.9 Agent controls: allowed profile digests, tools, roles, model access, max tasks/concurrency and expiry.
- F-04.10 Budget controls: execution minutes, runner resources, model calls/tokens/cost, storage and retention.
- F-04.11 Evidence requirements: mandatory artifacts, provenance, teardown, receipt and reviewer approval.
- F-04.12 Privacy controls: provider mode, data minimization, consent, redaction and no-source exfiltration.
- F-04.13 Policy test/preview: show effective rules and explain why a request is admitted/rejected.
- F-04.14 Policy rollback: select a prior version for new runs; never mutate already admitted run policy.
- F-04.15 Multi-approval policy changes for high-risk environments.

Acceptance:
- Invalid or overbroad policies fail before resource allocation.
- A run records the exact policy digest and resolved components.
- A policy change during a run does not change the admitted attempt.
- Environment overlays are deterministic and inspectable.

### F-05 Workflow Builder and workflow library
**Status:** PLANNED; current dashboard does not yet provide this product surface.

Required features:
- F-05.1 Create workflow from a reviewed template or blank typed DAG.
- F-05.2 Node catalogue: source validation, build, unit/integration test, static/security check, app start, API/browser probe, specialist-agent task, human approval, decision evaluation, evidence finalization, deployment observation.
- F-05.3 Typed inputs/outputs, schema version, dependency edges, deterministic ordering and bounded parallelism.
- F-05.4 Node timeout, retry, concurrency, resource budget and failure policy.
- F-05.5 Trigger types: manual, CLI, PR/push webhook, scheduled, deployment event and operator-triggered incident verification.
- F-05.6 Workflow variables are references to typed configuration or secret aliases; never raw secrets in workflow JSON.
- F-05.7 Version workflows immutably; a run pins workflow digest.
- F-05.8 Draft, validate, publish, deprecate and clone lifecycle.
- F-05.9 Graph validation: no cycles, missing nodes, invalid schemas, unbounded loops or privilege escalation.
- F-05.10 Replay/compare using the same workflow and different source/environment identities.
- F-05.11 Human approval step with reviewer, expiry, evidence context and immutable decision.
- F-05.12 Run visualization showing planned, ready, executing, blocked, skipped, failed and completed nodes.

Acceptance:
- Invalid workflow cannot be published or executed.
- A node cannot receive undeclared output or call an unregistered tool.
- retries are bounded and attempt-scoped.
- Workflow definition cannot change underneath an active run.

### F-06 Agent profiles, roles and lifecycle
**Status:** EXISTING FOUNDATION; current production-supported mission is a narrow deterministic admission-consistency inspector, not a multi-agent product.

Required features:
- F-06.1 Workflo-owned immutable registry of agent profiles.
- F-06.2 Role and profile taxonomy: planner (proposal only), test designer, test executor interface (no independent host authority), application explorer, API/browser observer, security reviewer, log/evidence analyst, failure analyst, policy auditor and report writer.
- F-06.3 Profile version, model/runtime identity, prompt/template digest, tool registry digest, input/output schemas, resource budget and revocation state.
- F-06.4 A task is bound to one run, attempt, sandbox, exact source, policy and agent profile.
- F-06.5 Agent may propose work only within allowed task types and capabilities.
- F-06.6 ToolGateway checks every invocation against signed/verified grant at call time.
- F-06.7 Agent output is an observation or proposal. It cannot set QA, Trust, receipt, gate outcome, approval or policy.
- F-06.8 Bounded task memory and run-scoped context; no implicit cross-project memory.
- F-06.9 Public event stream shows safe action summaries and evidence references, never hidden chain-of-thought or secrets.
- F-06.10 Human review and explicit disposition for high-impact findings.
- F-06.11 Profile registry supports suspend/revoke; active admitted run keeps its pinned profile but revocation rules may block future assignments.

Acceptance:
- Unknown, modified, revoked or role-mismatched profile is rejected.
- Agent cannot expand tools, role, budget, time, file scope or network.
- Malicious repository content cannot override system policy.
- Agent timeout/cancellation and output-schema failure produce explicit terminal task states.

### F-07 Orchestrator and agent-to-agent coordination
**Status:** PARTIAL FOUNDATION; current mission supervisor is sequential, single-task and development-only.

Required features:
- F-07.1 One canonical orchestrator owns workflow and mission execution lifecycle.
- F-07.2 Compile versioned templates into a typed, bounded DAG.
- F-07.3 Validate dependencies, cycles, node count, tool grants, scope and aggregate budgets before execution.
- F-07.4 Durable task state: pending, ready, running, completed, failed, blocked, cancelled, timed_out, skipped.
- F-07.5 Schedule tasks with bounded concurrency, fairness, priority and backpressure.
- F-07.6 Agent-to-agent messages pass through orchestrator only; no ungoverned direct channel.
- F-07.7 Typed message envelope: schema/version, message ID, run/attempt/task IDs, sender/recipient identities, correlation/causation IDs, idempotency key, created/expiry time, payload schema, artifact refs/digests and budget snapshot.
- F-07.8 Retry policy: retry only declared transient conditions; new attempt identity where execution isolation requires it; no retry on policy denial or deterministic QA fail.
- F-07.9 Cancellation propagation to child tasks and guest/runner; terminal only after required cleanup.
- F-07.10 Human approval gates and pause/resume with expiry.
- F-07.11 Orchestrator event ledger supports replay, restart recovery, orphan detection and reconciliation.
- F-07.12 Parallel task results are joined deterministically; conflict handling is explicit.
- F-07.13 Agents cannot message arbitrary tenants or enumerate other tasks.

Acceptance:
- Restart resumes or reconciles from durable state without duplicate side effects.
- Duplicate messages are idempotently rejected/acknowledged.
- Message schema, recipient scope and artifact access are validated.
- A child failure cannot be converted to success by a later agent message.

### F-08 Runs, executions and lifecycle
**Status:** PARTIAL / UNQUALIFIED; run admission, history and inspection foundations exist.

Required features:
- F-08.1 Create run from exact source/deployment identity, workflow and policy.
- F-08.2 Stable run ID and per-attempt ID; no reuse across retries.
- F-08.3 Transactional admission plus dispatch outbox.
- F-08.4 Queue position/eligible-capacity explanation, without fabricated ETA.
- F-08.5 Timeline from immutable events and current authoritative projection.
- F-08.6 Run list filtering by project, environment, workflow, source, status, actor and date.
- F-08.7 Run detail with execution, QA and Trust separated.
- F-08.8 Attempt history and comparison, retry history and failure classification.
- F-08.9 Idempotent cancellation request, acknowledged stop and teardown completion.
- F-08.10 Safe retry with a new attempt and clean sandbox; no duplicate admission on lost responses.
- F-08.11 Export run manifest and evidence bundle under permission.
- F-08.12 Retention/archive and immutable historical reference.
- F-08.13 Run correlation to PR, deployment, incident and environment.
- F-08.14 Clear distinction between not evaluated, blocked, failed, skipped and not applicable.

Acceptance:
- Run state changes only through authorized lifecycle authority.
- Guest and agent claims cannot transition product state.
- The browser and CLI see the same state from the same API.
- No run can become clean success before required evidence and teardown validation.

### F-09 Sandboxing and execution isolation
**Status:** PARTIAL / UNQUALIFIED; development Docker/namespace runtimes exist; strict production gate remains open.

Required features:
- F-09.1 Strict production runtime: a fresh Firecracker/KVM microVM for every run attempt under ADR-0022.
- F-09.2 No silent fallback. Docker, bwrap and namespaces are development/CI only and must be visibly classified as such.
- F-09.3 Pinned Firecracker/jailer, kernel, rootfs, guest image and toolchain digests.
- F-09.4 Host API limited to typed provision/status/capability delivery/shutdown/terminate/evidence/cleanup operations.
- F-09.5 No generic host shell, Docker socket or host filesystem mount exposed to guest.
- F-09.6 Fresh ephemeral disk and scratch; source read-only by default.
- F-09.7 CPU, memory, disk, PID, process, wall-time, output and concurrency limits enforced by host and guest as applicable.
- F-09.8 Egress default deny; dependency preparation uses a separately defined and bounded policy.
- F-09.9 Block cloud metadata and unapproved private/link-local destinations.
- F-09.10 Typed authenticated host/guest protocol with attempt binding, sequence numbers, message size caps, replay prevention and unknown-operation rejection.
- F-09.11 Agent ToolGateway capability checks at invocation time.
- F-09.12 Graceful shutdown, force terminate and independent host-side resource removal checks.
- F-09.13 Guest crash, VMM crash, host restart and control-plane outage recovery.
- F-09.14 Environment-aware execution: non-production source execution uses guest; production verification uses separately approved observe-only probes unless an explicit approved execution profile exists.

Acceptance:
- Real platform tests on authorized KVM; mocks only satisfy unit coverage.
- No run is reported isolated when strict backend is unavailable.
- Failed teardown prevents verified-clean trust and receipt.
- Cross-VM, host, metadata, private network and process escape tests fail safely.

### F-10 Verification profiles and test execution
**Status:** EXISTING FOUNDATION; end-to-end runner execution remains unqualified.

Required features:
- F-10.1 Versioned supported profiles with runtime/toolchain digest and test-report schema.
- F-10.2 Initial profile: Python + pytest. Subsequent: Node, Go, Java and explicit browser/application profiles.
- F-10.3 Discover project manifests without executing project code on the host.
- F-10.4 Resolve deterministic argv from a trusted profile, not arbitrary user-supplied shell.
- F-10.5 Separate dependency preparation from sealed execution and record network exposure.
- F-10.6 Capture JUnit/structured test outcomes, exit code, bounded logs, timings and artifact digests.
- F-10.7 Handle test discovery errors, malformed reports, partial reports, flaky tests and retries explicitly.
- F-10.8 Application start/readiness/health checks in the guest, when selected.
- F-10.9 API, browser and synthetic probes are profile-gated with explicit target allowlists.
- F-10.10 Security tests require explicit authorization and target scope.
- F-10.11 Report exact tests executed and skipped; do not infer coverage from a generic command success.

Acceptance:
- Pass, failing test, no tests, malformed report, dependency failure, timeout and cancellation all yield distinct correct outcomes.
- Test outcome matches runner exit code and validated report.
- Source and evidence digests bind to the same attempt.

### F-11 Evidence, artifacts and receipts
**Status:** EXISTING FOUNDATIONS; receipt v5 and trust closure remain unqualified.

Required features:
- F-11.1 Typed evidence manifest with artifact ID, classification, producer, run/attempt, media type, size, digest and provenance.
- F-11.2 Separate guest-claimed observations from host-measured facts.
- F-11.3 Append-only event/evidence ledger with canonical digest chain.
- F-11.4 Bounded artifact upload/download and authorization on every reference.
- F-11.5 Atomic artifact publication and orphan reconciliation after interrupted writes.
- F-11.6 Receipt validation before signing; no signing of partial or inconsistent evidence.
- F-11.7 Receipt binds source/deployment, policy, workflow, profile, runner, runtime image, attempt, results, evidence manifest and teardown record.
- F-11.8 Dedicated signer custody and key lifecycle; signer is not accessible to guest or agent.
- F-11.9 Offline verifier and explicit trust-anchor bundle.
- F-11.10 Tamper detection, wrong-key rejection, revoked key and unsupported schema behaviour.
- F-11.11 Exportable evidence package and reproducibility metadata.
- F-11.12 Retention, deletion and legal hold rules that preserve signed integrity where required.

Acceptance:
- Any byte mutation in signed content invalidates verification.
- Missing required evidence blocks clean success.
- Signed does not mean trusted unless key and evidence trust chain validate.
- No source, secrets, credentials, chain-of-thought or raw environment values in public evidence.

### F-12 Decision Engine
**Status:** OWNER-REPORTED COMPLETE; integrate and re-qualify, do not rebuild without a concrete failing requirement.

Required features:
- F-12.1 Deterministic evaluation of policy, workflow result, QA, trust and evidence completeness.
- F-12.2 Separate decision outcomes: allow, deny, require_review, inconclusive, hold/defer (exact wire enums to be frozen in canonical contract).
- F-12.3 Decision explains which rule, evidence and threshold caused it.
- F-12.4 Distinguish hard policy failure from advisory warning.
- F-12.5 Human override only through authorized, signed/recorded approval with reason, scope and expiry; never override immutable security invariants.
- F-12.6 Decision is versioned against policy digest and evidence set.
- F-12.7 Decision history is immutable and can be superseded only by a new evaluation.

Acceptance:
- Identical canonical inputs and version produce deterministic output.
- Missing or conflicting evidence yields hold/inconclusive, never implicit allow.
- Decision record references evidence and policy digests.
- Human override cannot change the underlying execution, QA or Trust facts.

### F-13 Intelligence
**Status:** OWNER-REPORTED COMPLETE; connect to durable, trusted run/environment data and re-qualify.

Required features:
- F-13.1 Cross-run trends for failures, regressions, flaky tests, recurring findings and policy denials.
- F-13.2 Environment health and deployment change correlations.
- F-13.3 Risk indicators based on explicit signals and versioned scoring rules.
- F-13.4 Cost, time, resource utilization, queue, runner capacity and agent usage analytics.
- F-13.5 Anomaly detection with explainable inputs, confidence and time window.
- F-13.6 Actionable recommendations linked to evidence and owner.
- F-13.7 Historical comparison and filter by project, environment, workflow, profile and time.
- F-13.8 Avoid double-counting retries and duplicate events.
- F-13.9 Mark data coverage gaps and stale ingestion clearly.

Acceptance:
- No unsupported inference from incomplete data.
- Metrics reconcile to canonical run/evidence records.
- Scoring is versioned and reproducible.
- Intelligence recommendations do not mutate policies or trigger production actions on their own.

### F-14 Memory
**Status:** PLANNED / NOT YET QUALIFIED AS A PRODUCT FEATURE.

Required features:
- F-14.1 Explicit memory scopes: organization, project, workflow, agent profile and run.
- F-14.2 Typed memory records: fact, pattern, decision, known issue, resolved issue, preference, environment constraint.
- F-14.3 Every memory item records provenance, source evidence refs, created/updated time, freshness/expiry, confidence and owner.
- F-14.4 Retrieval is scope-filtered and permission-checked before ranking.
- F-14.5 Memory never grants access or changes policy; it is context only.
- F-14.6 Secret/credential/PII detection and rejection before persistence.
- F-14.7 Retention, expiry, correction and deletion workflows with audit.
- F-14.8 Human confirm/reject for durable cross-run memory; agent can propose, not unilaterally promote.
- F-14.9 Conflicting facts retain provenance and are not silently merged.
- F-14.10 Deleting project or membership revokes memory access; legal retention follows explicit owner policy.

Acceptance:
- Cross-project and cross-tenant retrieval negative tests pass.
- Stale/conflicting memory is labelled and cannot override newer evidence.
- Memory item can be traced to source records.
- Deleted/revoked facts stop appearing in retrieval and exports according to retention contract.

### F-15 Runner and capacity management
**Status:** EXISTING FOUNDATION; strict production enrollment and execution unqualified.

Required features:
- F-15.1 Runner registration with one-time enrollment token.
- F-15.2 Key identity and rotation, certificate/host binding and revocation.
- F-15.3 Capability inventory: OS, architecture, hypervisor, kernel, runtime/image digests, resource capacity and policy features.
- F-15.4 Strict-eligibility assessment with evidence; no self-asserted capability.
- F-15.5 Pool membership and project assignment.
- F-15.6 Heartbeat, health, drain, maintenance and offline status.
- F-15.7 Capacity-aware dispatch using measured available slots and quotas.
- F-15.8 Leased attempt, fencing generation, expiry and single-run ownership.
- F-15.9 Revocation stops future claims and prevents stale evidence submission.
- F-15.10 Operator diagnostics and host lifecycle event stream.
- F-15.11 Reprovision/uninstall and key rotation.
- F-15.12 Runner upgrade with staged rollout, compatibility checks and rollback.

Acceptance:
- Expired/replayed enrollment denied.
- Stale runner or generation cannot heartbeat/complete/teardown another attempt.
- Drain claims no new work but handles current assignments according to policy.
- Scheduler never oversubscribes tested capacity.

### F-16 Budget, usage and quotas
**Status:** PARTIAL FOUNDATION; mission budgets/dispatch queue limits exist; product-wide accounting is unqualified.

Required features:
- F-16.1 Organization, project, workflow, run, task, agent and runner resource ceilings.
- F-16.2 Meter CPU, memory, disk, execution duration, queue time, artifact size, storage, requests and model tokens/cost when applicable.
- F-16.3 Hard ceilings are enforced server-side and at the runner; client counters are informational only.
- F-16.4 Soft alert thresholds, hard stop thresholds and maximum concurrent runs.
- F-16.5 Budget reservation at admission and reconciliation at completion/failure.
- F-16.6 Retry accounting and duplicate request handling.
- F-16.7 Per-environment cost and production probe rate limits.
- F-16.8 Forecasts label assumptions and cannot authorize spend.
- F-16.9 Export usage and audit adjustments.

Acceptance:
- Concurrent admission cannot overspend a hard budget.
- Counter reset, process restart or retries cannot bypass caps.
- Budget exhaustion stops new work safely and leads to cleanup.

### F-17 Integrations and automation
**Status:** PARTIAL / PLANNED.

Priority order:
1. GitHub App and repository metadata/source acquisition; scoped installation tokens never enter guest or logs.
2. GitHub Checks / commit status bound to repository, commit, run and evidence; no implicit write access beyond necessary status capability.
3. GitHub Actions reusable workflow or action as a client of Workflo API; no separate decision logic.
4. Deployment provider/webhook integrations with signature verification, replay protection and environment identity.
5. Notifications to approved channels with only authorized, redacted summary data.
6. Incident and observability systems as read-only signal sources initially.
7. Future integrations selected by customer demand and explicit connector security review.

Required integration behaviour:
- Signed webhook verification, replay/idempotency and timestamp tolerance.
- Narrow OAuth/App scopes and token expiration/revocation handling.
- Connector health and permission visibility.
- Rate limiting, retries with backoff, dead-letter visibility and operator replay.
- No integration may bypass policy, admission or audit.

### F-18 Web App
**Status:** PARTIAL / UNQUALIFIED. Existing routes include Overview, Projects, Members, Runs, Audit and Settings. New workflow/agent/intelligence surfaces are target scope, not existing UI claims.

Required feature areas:
- F-18.1 Overview: organization/project/environment health, recent runs, pending approvals, budget and runner alerts; every number links to source records.
- F-18.2 Projects: repository binding, members, default policies, environment map and project readiness.
- F-18.3 Workflows: list, create, edit draft, validate, version, publish, disable and inspect history.
- F-18.4 Workflow Agent Builder: configure registered profiles, role, allowed tools, budgets and handoff edges; cannot create arbitrary executable plugin.
- F-18.5 Agents: profile registry, versions, status, tasks, activity and results.
- F-18.6 Runs & Executions: create, queue, inspect attempts, logs, events, retry, cancel and compare.
- F-18.7 Sandboxing / Verification: runtime type, strict eligibility, policy, guest lifecycle, resource use, network posture, teardown and verification components.
- F-18.8 Decision: rule evaluation, rationale, evidence references, approvals, overrides and immutable history.
- F-18.9 Intelligence: trends, anomalies, cost/capacity and explainable recommendations.
- F-18.10 Memory: scoped facts/patterns, provenance, expiry, correction and deletion.
- F-18.11 Runner: pools, enrolled hosts, capability, capacity, health, drain, revoke and activity.
- F-18.12 Environments: local/dev/staging/production registry and verification coverage.
- F-18.13 Budget and Usage: limits, consumption, reservations, alerts and export.
- F-18.14 Audit: actor, action, target, scope, timestamp, outcome and evidence refs.
- F-18.15 Settings: identity, integrations, policies, security, retention and notification preferences.

UI acceptance:
- Responsive desktop/mobile layout, keyboard navigation, visible focus and accessible labels.
- Loading, empty, error, stale, permission-denied and partial-data states on every page.
- No fabricated progress, ETA, green outcome or unsupported trust badge.
- Event streams reconnect with cursor and deduplicate; refresh shows authoritative state.

### F-19 CLI and local tools
**Status:** PARTIAL / UNQUALIFIED across Python and Go surfaces.

Native Go CLI is the target installable command-line client under ADR-0024; FastAPI remains the control plane. Python CLI remains supported as current executable preview/reference until parity is proven and migration is explicitly accepted.

Required command families:
- init, doctor, version, completion;
- auth login/logout/status/whoami;
- org/workspace/project list/select/show;
- connect GitHub and repository list/status/disconnect;
- env list/show/select/doctor;
- policy validate/show/effective;
- workflow list/validate/run/status;
- run submit/list/status/watch/cancel/retry/logs/compare;
- runner enroll/status/capabilities/drain/revoke;
- agent/profile list and bounded inspection commands;
- evidence list/export/inspect;
- receipt verify (offline);
- decision explain/approve/reject (authorized only);
- intelligence report;
- memory search/inspect/propose/confirm/delete (scope-authorized);
- budget usage and limits;
- config get/set/validate with redaction.

CLI acceptance:
- Help covers every supported command and identifies unavailable/development-only commands.
- JSON output is stable and schema-versioned.
- Stable exit codes distinguish argument/config, auth, policy, connectivity, execution, QA failure, trust failure, cancellation and unknown.
- No secret in argv, config, stdout/stderr or crash report.
- Local source is never silently uploaded.
- Dry-run performs no remote admission or sandbox creation.

### F-20 Desktop preview and distribution
**Status:** PARTIAL PREVIEW; not equivalent to the full CLI/web verification product.

Current Windows/macOS preview packages are a separate local manifest-verification path. The local desktop verifier must remain honestly labelled until owner acceptance, signing/notarization and the shared execution/evidence journey are complete.

Target features:
- Clean install, update, diagnostics, secure local state and uninstall.
- Verify a local checkout manifest at a pinned full commit.
- Connect to shared workspace using the same identity and run contract, if/when approved.
- Show current run state and evidence links without creating a second execution authority.
- OS code signing, macOS notarization, installer provenance and rollback.
- Clear separation between local manifest verification and sandbox-backed application QA.

### F-21 Observability and operations
**Status:** PARTIAL FOUNDATION / UNQUALIFIED.

Required features:
- Structured logs, metrics and traces with run/attempt/task/runner correlation IDs.
- Queue age, claim latency, lease expiry, runner health, sandbox boot, test duration, teardown latency, evidence upload, verification and signing metrics.
- Redaction and tenant-aware access to telemetry.
- Alerts for stuck queues, runner loss, orphan sandboxes, cleanup failures, signing errors, evidence gaps, quota anomalies and backup failures.
- Health/readiness endpoints distinguish control plane, database, queue, runner and artifact storage.
- Backup, point-in-time recovery, restore rehearsal, key recovery and rollback runbooks.
- Operational incident playbooks and incident review.
- RPO/RTO are explicit owner-approved values, not guessed defaults.

Acceptance:
- Alert can be traced to source metric and run.
- Restore drill proves data and evidence consistency.
- Operations cannot silently clear a trust or cleanup failure.

### F-22 Enterprise governance and lifecycle
**Status:** PLANNED.

Required features:
- Policy and workflow ownership, approvals and change history.
- Audit export and retention controls.
- Data residency and deployment topology documentation.
- SSO/SCIM and centrally managed identities.
- Organization/project isolation, customer-controlled runners and BYOK.
- Evidence retention, legal hold and deletion policy.
- Change management, security review and exception expiry.
- Vendor, dependency, SBOM, license and vulnerability management.
- Disaster recovery and incident response.
- Release provenance and signed installers.

Acceptance:
- Enterprise controls have explicit supported scope and no implied compliance certification.
- All exceptions have an owner, rationale, scope, expiry and audit record.

## 5. Cross-cutting non-functional requirements

| ID | Domain | Requirement |
|---|---|---|
| NFR-01 | Security | Default deny; least privilege; no silent fallback; tenant isolation at API and database. |
| NFR-02 | Integrity | Canonical schemas/digests; append-only evidence; source/policy/runtime/attempt binding. |
| NFR-03 | Availability | Durable outbox; idempotent APIs; recovery from lost response, process restart and worker loss. |
| NFR-04 | Performance | Measure admission, dispatch, boot, execution, evidence and teardown separately; define SLOs from measured pilot baselines. |
| NFR-05 | Scalability | Enforce capacity based on measured slots; bounded queue and concurrency; backpressure. |
| NFR-06 | Privacy | Source and secrets stay customer-controlled by default; metadata-only cloud inference only with explicit consent and allowlist. |
| NFR-07 | Accessibility | Keyboard operation, visible focus, semantic labels, contrast and responsive layout. |
| NFR-08 | Portability | Versioned contracts; platform-specific backend adapters; no false equivalence across runtimes. |
| NFR-09 | Reproducibility | Exact source, policy, workflow, agent/profile, image and toolchain digests. |
| NFR-10 | Operability | Health, logs, metrics, traces, alerting, backup, recovery and release rollback. |
| NFR-11 | Explainability | Each decision and intelligence claim links to evidence and discloses uncertainty. |
| NFR-12 | Compatibility | Additive API and schema evolution; legacy receipts remain verifiable; explicit migrations. |

## 6. Cross-feature invariants

1. Every run binds a unique run ID and attempt IDs, source/deployment identity, project, environment, policy digest and workflow digest.
2. Every state transition is authorized, durable, ordered and auditable.
3. Retries create a new attempt and fresh execution boundary; source/policy identity is retained unless an explicitly new run is requested.
4. The guest and agent cannot promote their own claims to QA, Trust, decision or receipt.
5. A strict production execution run must use Firecracker/KVM and must fail closed when ineligible.
6. Docker and bwrap/namespace outputs are development/CI evidence only.
7. Production environment verification is read-only by default and separately policy-scoped.
8. Evidence publication is atomic, bounded and digest-addressed.
9. Trust is computed by verifier over evidence and teardown; UI labels do not confer trust.
10. Memory and intelligence are informational; they never grant permission or mutate policy.
11. Every connector/webhook has authentication, scope, expiry, replay defense and audit.
12. Every budget is enforced on the server/runner, not just displayed in a client.
13. Every UI action is backed by an authorized API and an observable success/failure state.
14. Every advertised CLI command must work, or clearly state why it is unavailable.
15. No environment is treated as safe merely because it is named development, staging or production; its actual identity and policy are verified.

## 7. Acceptance definition for a feature

A feature may be marked ACCEPTED only when all conditions are met:

- Requirement IDs and owner are recorded.
- API/schema/data model and migrations are reviewed where applicable.
- Positive, negative, boundary and authorization tests are in the catalogue and pass.
- Relevant service integration uses real dependencies where correctness depends on them.
- Security/privacy and failure-injection cases pass.
- User-facing UI/CLI path is tested end-to-end.
- Documentation, diagnostics and operational impact are updated.
- Evidence report identifies exact source SHA, environment, command, exit status, pass/fail/blocked/not-run/skipped counts and artifact digests.
- High-risk security, tenancy, source custody, sandbox, egress, credentials and signing changes receive independent review and required human acceptance.
- No skipped or unavailable mandatory gate is counted as passed.

## 8. Traceability

Implementation work packages must cite one or more feature IDs F-01 through F-22 and requirement IDs NFR-01 through NFR-12. Test cases must reference those IDs. A feature cannot be closed without linked test-case IDs and evidence-run IDs.

