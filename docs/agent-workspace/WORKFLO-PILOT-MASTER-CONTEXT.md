# WORKFLO — Pilot Master Development Context

**Document type:** Consolidated product, architecture, implementation and acceptance brief  
**Purpose:** A single execution context for building the first complete Workflo pilot with limited money, model usage and engineering capacity  
**Repository:** Kshitij-Tripathi87/workflo  
**Source snapshot inspected:** GitHub main at 8a21d4b9bd089bbfafc752b4e14d1561e827f473  
**Prepared:** 30 November 2026  
**Execution model:** One capable implementation agent at a time, continuous automated testing, selective independent review for high-risk changes  
**Pilot target:** One complete, real, independently verifiable software-test run  
**Model/API ceiling:** USD 7.50 total unless the owner changes it  
**Infrastructure assumption:** No Workflo-funded execution fleet; use an owner-authorized or customer-owned Linux/KVM host

---

## 0. How to use this document

This is the primary context document for the resource-constrained Workflo pilot. It consolidates the active product requirements, architecture decisions, repository boundaries, implementation plans, API contracts, security requirements, test strategy, budget rules and release acceptance criteria that are distributed across the repository.

It is a **synthesized master brief**, not a blind concatenation of every Markdown file. A literal concatenation would preserve obsolete model assignments, conflicting historical plans, stale audit results and outdated product descriptions as if they were current instructions. This document instead:

1. Preserves substantive requirements needed to build and accept the pilot.
2. Identifies accepted architecture decisions and proposed decisions. The agent may use scoped pilot interpretations without repeated owner ratification.
3. Separates current repository facts from historical status reports.
4. Resolves the operating model for a small team and limited budget.
5. Links to the original documents for deeper detail and traceability.
6. States what is in the pilot, what is deferred, and what evidence is required before a capability can be accepted.

Original documents remain unchanged except for the small instruction pointer in AGENTS.md. This master brief does not silently ratify an ADR or change an API contract.

### 0.1 Authority and precedence

Apply this precedence:

1. **Human product owner:** sets the product goal and hard limits once. The owner has delegated day-to-day pilot engineering decisions and execution to one autonomous implementation agent; routine step-by-step approvals are not required.
2. **Accepted ADRs:** currently ADR-0022 and ADR-0024 are the most relevant accepted implementation decisions.
3. **Product boundaries and security invariants:** define maintained, supporting, legacy and out-of-scope repository paths.
4. **This Pilot Master Context:** governs the lean pilot staffing and implementation strategy. It supersedes the old five-model assignment for this pilot only.
5. **Canonical schemas and versioned contracts:** define wire compatibility. For proposed ADRs, the agent may adopt the narrowest safe pilot interpretation and record it as a Pilot Decision without changing the formal ADR status or waiting for a separate approval.
6. **Detailed specifications:** CLI, M1 API, runner, receipt, KVM and quality documents provide detail within the boundaries above.
7. **Current source code and tests:** final truth about what exists and what works. Documentation is not implementation evidence.
8. **Historical blueprints, old agent workplans and old audit snapshots:** background only unless expressly re-adopted.

This brief supersedes the fixed rule that Claude Sonnet 5.5 must be the sole implementer and the mandatory five-model allocation **for this pilot execution strategy**. Owner decision PILOT-007 (30 November 2026) names the single implementation agent (the Codex CLI agent in `docs/pilot/EXECUTION-RUNBOOK.md`) and the review-only independent reviewer (ChatGPT, GPT-6); `docs/pilot/IMPLEMENTATION-MASTER-PLAN.md` is the consolidated phase plan. It does not supersede accepted isolation requirements, secret handling, compatibility, testing or release gates.

### 0.1.1 Standing authorization — do not request routine approvals

The owner has given a standing instruction to execute the pilot, not merely prepare plans. Treat this as authorization to proceed through all in-scope engineering stages without asking the owner to approve each task, phase, file edit, technical choice, test run, repair, or documentation update.

The single implementation agent is authorized to:

- Read the relevant repository, all required source files and historical agent plans.
- Consolidate and execute the work previously split across architecture, CLI, API, runner, security, privacy, distribution, dashboard QA and release-verification agents.
- Make ordinary implementation and integration decisions within this master brief and the accepted ADRs.
- Resolve proposed-ADR details for the pilot using the safest backward-compatible interpretation; record the decision, rationale and tests in the pilot decision log. Do not pause for a separate owner ratification at every contract stage.
- Create/edit/delete ordinary task-owned source, test and documentation files when necessary; add focused regression and adversarial tests.
- Install standard development dependencies, run local commands and tests, run existing CI checks, diagnose failures and make bounded fixes.
- Continue from one phase to the next automatically when its objective is met. Do not stop after producing another plan or ask “shall I proceed?”.
- Perform routine engineering verification and all automated/adversarial testing previously assigned to specialist agents. This does not waive the owner-selected review model: Codex CLI is the sole production writer; ChatGPT (GPT-6) is review-only and must independently review Tier-3 security changes, with the human/security review required by the execution runbook. No second production writer or specialist-agent roster is introduced.
- Create and use a task branch, make commits on that branch, push the branch, and create/update a PR as the normal delivery path. Keep work off main until it is ready for integration.

**No approval gates between normal engineering stages.** The agent must not ask for permission to inspect, implement, run tests, fix a reproducible defect, update the plan, choose a conservative technical option, or proceed to the next in-scope task. Report progress and decisions; do the work.

The agent must still respect hard product and safety boundaries. It must not:
- Exceed the USD 7.50 model/API ceiling or consume the USD 0.75 reserve.
- Invent access to a KVM host, private repository, signing key, cloud account or secret. Use only credentials and infrastructure already available to the authorized workflow.
- Publish a public release, deploy to production, alter production data, rotate/delete production credentials, change GitHub/repository administration, change paid subscriptions, or perform destructive external operations.
- Weaken Firecracker/KVM, privacy, source-custody, tenant-isolation, receipt or mandatory test requirements to make a gate green.
- Merge to main without a separate explicit merge instruction. This does not stop implementation or PR work; it only keeps integration reviewable.

If a required external resource is genuinely unavailable (for example, no authorized /dev/kvm host), record the exact blocker, complete all work that can be completed safely, and continue with other non-blocked tasks. Do not turn a missing prerequisite into an approval question or a false pass.


### 0.2 Source snapshot and Go CLI qualification

The source audit for this document was performed against main at:

    8a21d4b9bd089bbfafc752b4e14d1561e827f473

The master brief was subsequently merged through PR #73. Its then-current main commit was 808d88a1b0b34315b1b4d89477ff91e1af38d237. Re-audit actual source before implementing any task; these SHAs describe the documentation baseline, not a guarantee that source has remained unchanged. The user-reported local commit df243977a81b54fcac8b71ee5788729b5565328a was not used as the audit base.

The main tree at the audited base commit contains the Python CLI, FastAPI control plane, Python Firecracker host/runner foundation, guest engine and schema packages. It does **not** contain a committed apps/workflo-cli-go module or Go module file. Earlier reports of a Go CLI refer to untracked working-tree state and cannot be recovered from the committed main tree. This document does not claim that code exists or has passed tests.

**Pilot decision:** stop waiting for an unavailable untracked archive as a prerequisite. Start from the committed repository and implement the minimal native Go CLI required by accepted ADR-0024, using the existing Python CLI as a behavior reference. This is the first committed-repository implementation of the accepted native CLI, not a rewrite of the existing Python product and not permission to create a competing second CLI. If the old untracked source later becomes available, compare it and selectively reuse compatible work.

---

# 1. Strategy: one complete pilot, one active writer, continuous testing

## 1.1 What we are optimizing

Optimize for the first reproducible end-to-end proof with the least coordination overhead. The owner does not want five specialist agents, multiple implementation workstreams, or a plan that pauses at every stage for approval.

**One agent does the entire pilot.** The chosen agent is the single technical owner across architecture, implementation, CLI, control plane, runner, source acquisition, security, privacy, integration, testing, bug fixing, evidence, dashboard QA when reached, packaging groundwork and release-readiness reporting.

The former specialist responsibilities are consolidated as follows:

| Former responsibility | Now performed by the single pilot agent |
|---|---|
| Architecture / integration | Inspect architecture, make coherent design choices, resolve conflicts, maintain decision log and integrate the system |
| DeepSeek / CLI-runner lifecycle and real KVM verification | Implement and test CLI, runner, claim/lease, lifecycle, Firecracker integration and real-host tests |
| GLM / API contracts, connectors and distribution | Implement API compatibility, golden contracts, source connector, CLI output/errors and packaging tests |
| MiniMax / security, privacy and adversarial QA | Implement controls, threat-led tests, privacy/secret checks, adversarial fixtures and regression tests |
| Gemini / dashboard, browser and accessibility QA | When the core path is proven, implement the bounded dashboard workflow and run browser, accessibility and responsive checks |

There are no separate agent queues or required specialist handoffs. Routine work does not wait for a second AI implementation agent; Tier-3 security changes require independent GPT-6 review and the human/security review required by the execution runbook before closure. It verifies through deterministic tests, security checks, independent verifier binaries/processes, real KVM evidence and offline receipt verification.

## 1.2 “Build the full thing in one go” — precise interpretation

Build the **full pilot product path** as one integrated effort:

    CLI
      -> authentication
      -> exact source revision
      -> run admission
      -> durable dispatch
      -> customer runner
      -> Firecracker/KVM microVM
      -> deterministic test execution
      -> evidence collection
      -> independent teardown verification
      -> signed receipt
      -> offline verification

“One go” does not mean a giant untested code dump or a simultaneous rewrite of every subsystem. It means one agent owns the complete outcome and implements it through short, tested increments. The agent must continue automatically from one increment to the next; it must not return a plan and wait for approval.

The pilot is complete when this path works on real KVM and its receipt verifies independently. It is not complete because an isolated CLI, API, dashboard or sandbox component works.

## 1.3 Agent capability and autonomy

Choose one capable coding agent for the full effort. It must be able to inspect the repo, edit all in-scope Workflo paths, use shell tools, run the relevant language toolchains, install normal development dependencies, operate Git branches/PRs and interpret test failures.

The same agent owns:
- system design and integration;
- every in-scope production implementation;
- test authoring and execution;
- API/schema/contract compatibility;
- CLI/runner/guest/control-plane work;
- security/privacy and adversarial verification;
- dashboard/browser/accessibility work after its dependency gates;
- bug triage, repair and regression;
- evidence collection, receipt verification and release-readiness report.

Do not assign a second model by default. Do not ask the owner to choose a model for every phase. Do not stop because the former agent roster has no member assigned to a task. The active agent absorbs that responsibility.

The agent is not allowed to invent test results or call mocks real KVM. “Independent verification” means the verifier is a distinct executable/process or evidence path where required—not that a second AI model must be called.

## 1.4 Autonomous engineering loop

For every task the agent must:

1. Inspect the relevant implementation and tests.
2. Write or identify a failing acceptance/regression test.
3. Implement the smallest complete change.
4. Run focused tests and affected integration suites.
5. Run security/negative tests where relevant.
6. Fix failures and repeat the exact failing tests.
7. Inspect the diff, API/schema impact and generated artifacts.
8. Update the work log, decision log and next task.
9. Continue to the next dependency-ready task without asking the owner.

The agent should ask no routine questions. When choices are ambiguous, choose the smallest backward-compatible implementation that preserves accepted ADRs, fails closed at security boundaries and is easy to reverse. Record the assumption and continue.

## 1.5 Working discipline

- One active implementation agent and one product branch/worktree.
- Start from the latest main SHA and record it.
- Preserve Python CLI/host until replacements have parity and evidence.
- No concurrent production writers.
- No unnecessary Git worktree complexity.
- No large speculative rewrites or unrelated formatting.
- Commit and push work to the task branch and maintain a PR as the reviewable delivery path.
- Do not merge to main, deploy, publish or alter production resources unless separately instructed.
- Never place secrets, customer data, signing keys or credential stores in model context.

---

# 2. Product definition and pilot outcome

## 2.1 What Workflo is

Workflo is software execution assurance and trust infrastructure. It accepts an exact source revision and an explicit policy, executes approved checks in a controlled environment, captures bounded evidence, independently verifies cleanup and creates a signed receipt that can be checked without trusting the original Workflo process.

Workflo must distinguish three independent questions:

1. **Execution outcome:** Did the infrastructure and execution lifecycle complete correctly?
2. **QA outcome:** What did the declared checks establish about the software?
3. **Trust outcome:** Was the policy, execution boundary, evidence and teardown sufficiently verified?

A test may fail while the execution and evidence remain trustworthy. A test may pass while teardown is unknown, in which case the run is not a clean trusted success.

Workflo must never claim that it proves software is defect-free. It attests only to the declared scope, source, policy, runtime and evidence.

## 2.2 First pilot outcome

A user must be able to:

1. Install and run the native workflo CLI.
2. Authenticate using the supported user authentication flow.
3. Select an authorized project/repository.
4. Resolve and display an immutable full commit SHA.
5. Submit a run against a versioned test profile and policy.
6. Receive a durable run identity and status.
7. Have an eligible customer-controlled Linux/KVM runner claim the work.
8. Acquire exactly the selected source revision.
9. Start a fresh Firecracker microVM for the attempt.
10. Execute a pinned Python/pytest profile inside the guest.
11. Collect bounded output, test report and evidence.
12. Independently verify host-side VM and resource teardown.
13. Generate a signed receipt only after required validations.
14. Verify the receipt and evidence offline using an explicit trust anchor.

The first workflow should not require hosted LLM inference, an AI planner, a dashboard feature, a Workflo-hosted runner fleet or a paid inference service.

## 2.3 Pilot scope versus long-term Workflo

| Included in first pilot | Deferred until pilot proof |
|---|---|
| Native Go CLI for core workflow | Full command parity and all package managers |
| One supported user/project/workspace path | Complete enterprise membership, team roles and RBAC |
| GitHub-first source flow | Broad connector marketplace |
| One exact commit SHA | Complex multi-source monorepo orchestration |
| One pinned Python/pytest profile | Node, Go and Java profile families |
| One customer-controlled Linux x86_64 KVM runner | Hosted execution fleet and autoscaling |
| Existing Firecracker host integration | Full Go runner migration if it delays first proof |
| Deterministic core tests | Deep AI-assisted browser/API exploration |
| Explicitly authorized security tests only | General-purpose autonomous security testing |
| Evidence, teardown and signed receipt | Automatic patch apply, merge and deployment |
| Offline receipt verification | Feature-complete dashboard |
| Basic run status and cancellation | Billing, marketplace, provider catalog and analytics |

Do not make incomplete deferred features appear available through the CLI or dashboard.

---

# 3. Current repository truth and boundaries

## 3.1 Active Workflo paths

The repository's product boundary document identifies these maintained surfaces:

| Path | Responsibility | Pilot treatment |
|---|---|---|
| apps/workflo-cli/ | Existing Python CLI | Preserve as behavior reference and compatibility path |
| apps/workflo-cli-go/ | Native Go CLI target | Absent from committed main; create minimal accepted module under ADR-0024 |
| apps/control-plane/ | FastAPI control plane, auth, run admission, dispatch and PostgreSQL integration | Preserve and extend additively |
| worker/ | Python Firecracker/jailer host foundation | First host implementation/reference; audit and complete its real KVM path |
| apps/worker-engine/ | Guest-side execution engine and adapters | Preserve and use for first deterministic profile |
| packages/workflo-schema/ | Pydantic schema and JSON Schema exports | Existing canonical contract source used for the pilot; ADR-0015 formal status remains Proposed |
| packages/workflo-utils/ | Shared Python utilities | Preserve and reuse where appropriate |
| packages/npm-workflo/ | Existing npm wrapper that creates a Python venv/installs wheels | Do not expand now; migrate to native binaries only after CLI behavior stabilizes |
| apps/dashboard/ | Workflo Next.js dashboard shell | Audit only; feature expansion follows working execution path |
| apps/sandbox-executor/ | Docker development executor | Development/CI only; never strict production fallback |
| packages/sandbox-runtime/ | Namespace/bwrap development runtime | Development/CI only; never strict production fallback |
| supervisor/ | Development namespace supervisor | Development/CI only; not proof of production Firecracker |

Supporting paths:

- packages/contracts/ is a TypeScript mirror/compatibility surface, not a second canonical authority.
- packages/db/, packages/events/, packages/sandbox/ and related TypeScript rebuild paths must not become competing production runtimes or schema authorities.
- workflo-ai-integration/ is scaffolding intended to be consolidated into the worker when relevant adapters and acceptance gates exist.
- Existing CI workflows are in .github/workflows/.

## 3.2 Paths not to extend for Workflo Trust

Do not extend these for Workflo Trust pilot functionality:

- backend/ and frontend/ — adjacent Cortex Autopilot product.
- action/ — archived GitHub Action wrapper unless explicitly re-adopted.
- examples/ — historical generated/demo artifacts, not canonical acceptance fixtures.
- ci-templates/ — archived GitLab template; repository CI is GitHub Actions.
- infra/ — historical/unvalidated deployment shapes until expressly re-adopted.
- docs/benchmark_results_2026.md — synthetic figures, not measured benchmark evidence.
- root agent-workspace/ — compatibility links and historical planning only.
- docs/agent-workplans/ — historical model-specific workplans, not current pilot assignments.

Do not move, delete, mass-rename or reformat unrelated paths as cleanup.

## 3.3 Current implementation gaps to revalidate

The M1 API contract document records these source-level findings. Its embedded baseline is older than the current main commit, so recheck relevant symbols before making changes:

- Existing /v1/runs is primarily an API-key-based compatibility interface and is not the proposed M1 user-bearer flow.
- The existing dispatcher/outbox durably records run intent but its audited adapter calls SandboxExecutor, not Firecracker.
- The Firecracker host foundation under worker/ is not connected end-to-end through a complete registered runner API in the audited baseline.
- The audited identity/project model is simpler than the future organization/team model.
- SourceSpec V1 accepts 7–64 hexadecimal characters in the audited schema, while M1 requires exact full commit identity. Do not silently change V1 semantics.
- Receipt V5 structures and local development verification exist in part, but they do not establish real MicroVM teardown or production signer acceptance.
- KVM capability tests do not establish real boot, guest execution and independent teardown.
- The dashboard is a shell, not a finished run/evidence product.

These are documented findings, not substitutes for fresh source inspection.

## 3.4 Existing CI workflows

The repository contains, among others:

- .github/workflows/ci.yml
- .github/workflows/workflo-cli.yml
- .github/workflows/control-plane.yml
- .github/workflows/worker.yml
- .github/workflows/dashboard.yml
- .github/workflows/linux-gate.yml
- .github/workflows/validate.yml
- .github/workflows/security-scan.yml
- .github/workflows/p4-gate4-real-artifacts.yml
- .github/workflows/p4-model-acceptance.yml
- .github/workflows/workflo-npm.yml
- .github/workflows/cd.yml

Inspect each workflow and execute its real commands. Do not assume a workflow is green based on its name or prior audit.

---

# 4. Binding architecture decisions

## 4.1 ADR-0022 — Firecracker/KVM production boundary

**Status: Accepted.**

- Every strict production run attempt uses a dedicated fresh Firecracker/KVM microVM.
- Firecracker and jailer binaries, guest kernel and root filesystem are pinned and verified.
- Each attempt receives a fresh writable disk/workspace.
- Host/guest communication uses a narrow typed protocol.
- The guest cannot access generic host shell, Docker socket, host filesystem, signing key or broad host network.
- Teardown is independently checked by the trusted host.
- Missing KVM, missing artifacts or failed controls make a runner ineligible.
- No silent fallback to Docker, bwrap, namespaces or host execution.
- Development/CI runtime results must be marked non-MicroVM and cannot satisfy Gate B.

## 4.2 ADR-0024 — Native Go CLI and incremental Go runner migration

**Status: Accepted by owner decision, 28 November 2026.**

- Go is the language for the native workflo CLI.
- The CLI must not require Python, Node or a model runtime to execute.
- Go is the target language for the customer runner host agent, but migration is incremental.
- FastAPI remains the control plane.
- The Python Firecracker host under worker/ remains the behavioral/integration reference until the Go path passes contract parity, real KVM Gate B and end-to-end receipt verification.
- Guest engines may remain Python/Node/Go/Java as appropriate.
- No big-bang rewrite and no parallel second Firecracker manager.
- CLI is cross-platform; strict runner support initially targets eligible Linux x86_64 KVM.
- macOS and Windows clients connect to a customer-owned Linux runner. WSL2 or Docker is not strict isolation.
- Prefer CGO-free CLI builds; inspect actual binary dependencies rather than assuming static linkage.
- First vertical slice is one deterministic, full-SHA Python/pytest run with evidence, independent teardown and offline receipt verification.

**Resource-saving interpretation:** do not migrate the entire Python host to Go at the same time as the first real Firecracker integration. Prove one working path using the existing Python host first. Then migrate host components incrementally without creating a second manager.

## 4.3 Proposed ADRs — pilot adoption without repeated approvals

The ADR index retains the following formal statuses. The single implementation agent does not need separate owner approval to use a scoped, backward-compatible pilot interpretation. It records the exact choice in the Pilot Decision Log and leaves the formal ADR status unchanged.

| ADR | Subject | Formal status | Single-agent pilot handling |
|---|---|---|---|
| ADR-0015 | Canonical contracts home | Proposed | Use existing packages/workflo-schema and validate mirrors; log pilot decision |
| ADR-0016 | Canonical JSON and evidence chain | Proposed | Reuse existing canonical implementation and golden vectors; add compatibility tests; do not invent a second digest scheme |
| ADR-0017 | Run lifecycle and three outcomes | Proposed | Use existing lifecycle types and trusted transition authority; preserve V1 projection |
| ADR-0018 | Receipt V5 and isolated signer | Proposed | Reuse V5 structures where valid; fail closed if production signer/teardown evidence is unavailable |
| ADR-0019 | Immutable execution policy bundle | Proposed | Implement only the minimum immutable policy digest/admission required for the pilot |
| ADR-0020 | Event, finding and evidence contracts | Proposed | Reuse typed event/evidence models and scope validators; add no chain-of-thought fields |
| ADR-0021 | Patch proposal/approval | Proposed | Deferred; suggestions only, no patch application in pilot |
| ADR-0022 | Firecracker/KVM boundary | Accepted | Binding; no strict fallback |
| ADR-0023 | Agent runtime/capability contracts | Proposed | Deferred until deterministic Core pilot is accepted; agent cannot self-grant capabilities |
| ADR-0024 | Native Go CLI and incremental Go runner | Accepted | Binding; Go CLI first, runner migration incremental |

Do not change the formal status of proposed ADRs merely to get implementation moving. Adopt only the scoped decisions needed for the pilot, record them, and continue. ADR-0021 and ADR-0023 remain deferred while patch application and agentic DAG execution stay out of scope.

## 4.4 Preserve compatibility

- Keep /v1 API behavior stable for existing callers.
- Add a versioned M1 API surface; do not change V1 semantics in place.
- Keep receipt v1–v4 verification available.
- Do not change canonical schema semantics without versioning, fixtures and compatibility tests. The single agent may implement a necessary versioned delta and record it in the Pilot Decision Log; no extra owner approval is required for an in-scope change.
- Generate Go contract bindings or validate them against canonical Python schemas; do not create a second authority.
- Keep the Python CLI and Python host until new behavior is proven and migration/rollback is accepted.

---

# 5. Target architecture for the pilot

## 5.1 Client plane — native Go CLI

Responsibilities:

- Parse commands and validate input.
- Authenticate the user.
- Resolve and display the exact source commit.
- Select project, test profile and runner.
- Submit an idempotent run request.
- Show queued/running/completed state.
- Request cancellation.
- Retrieve authorized evidence and receipt.
- Verify evidence and receipt offline.
- Provide stable human-readable and JSON output.

The CLI does not execute repository-controlled code on the user's host. It does not decide whether a runner is secure; it reports server and runner evidence.

## 5.2 Control plane — existing FastAPI/Python

Responsibilities:

- User identity and authorization.
- Project/workspace scope.
- Run admission and policy validation.
- Idempotency and durable Run/Attempt/Outbox persistence.
- Runner enrollment and authorization.
- Capability and capacity matching.
- Assignment and lease management.
- Event/status projection.
- Evidence and receipt references.
- Audit metadata and rate limits.

The control plane is not a source-code execution service. PostgreSQL is the production durable source of truth. SQLite and in-memory dispatch are development/test only. Production startup must fail closed when required database, RLS, encryption, dispatcher or idempotency controls are absent.

## 5.3 Customer runner — existing Python host first

Use the existing worker/ Firecracker host foundation as the initial execution path. Migrate to Go incrementally only after the end-to-end behavior is proven and the migration does not create a second VM manager.

Responsibilities:

- Enroll as a separate runner principal.
- Claim only authorized assignments.
- Validate assignment signature, attempt, policy and artifact digests.
- Reserve capacity.
- Acquire the exact source revision.
- Create and supervise a fresh Firecracker microVM.
- Enforce resource and network policy.
- Communicate through typed host/guest protocol.
- Collect trusted host lifecycle observations.
- Request shutdown and force termination when needed.
- Independently verify teardown.
- Produce/forward validated evidence and receipt inputs.

## 5.4 Guest execution plane

The guest receives only:

- immutable run and attempt identity;
- approved source snapshot;
- pinned runtime/toolchain image;
- explicit test profile and exact argv;
- policy digest and bounded capabilities;
- narrowly scoped, expiring run capability if required.

The guest does not receive:

- GitHub installation token;
- Workflo signing key;
- runner identity private key;
- provider API key;
- host filesystem mount;
- Docker socket;
- generic host command API;
- unbounded network egress;
- authority to change admitted policy.

## 5.5 Evidence and verification plane

- Guest output is an untrusted observation until validated.
- Host lifecycle evidence is separate from guest-reported evidence.
- A trusted verifier validates the receipt payload before signing.
- Signing key remains outside the guest and ordinary workload process.
- Offline verification does not require the control plane or internet.

---

# 6. End-to-end pilot workflow

## Step 1 — Client preflight

The CLI must:

- Parse and validate all arguments.
- Validate configuration.
- Confirm authentication and selected project.
- Detect whether the machine is only a client or an eligible Linux/KVM runner.
- Report client readiness separately from strict runner eligibility.
- Reject contradictory flags.
- Perform bounded metadata detection only.
- Never execute repository code during init or preflight.

Minimum user journey:

    workflo --help
    workflo --version
    workflo doctor
    workflo init
    workflo auth login
    workflo auth status
    workflo auth logout
    workflo run
    workflo status RUN_ID
    workflo cancel RUN_ID
    workflo verify --offline

Exact flags, JSON output, error categories and exit codes must be frozen against the current CLI product spec and Python compatibility fixtures.

## Step 2 — Immutable source identity

For the first GitHub pilot:

- Accept a repository URL and resolvable ref.
- Resolve the ref to the full object ID before admission.
- Display the full SHA to the user.
- Bind repository identity and full SHA into the request.
- Reject abbreviated SHA as the final admitted source identity.
- Branch movement after admission cannot change the requested revision.
- Runner fetches the exact requested object, not current branch head.
- Verify repository permission before allocating a VM.

Source acquisition must define/test:

- file count and total-byte ceilings;
- per-file size ceiling;
- absolute and traversal path rejection;
- symlink policy;
- submodule policy;
- Git LFS policy;
- ignored/hidden file policy;
- nested .git handling;
- secret file handling;
- deterministic inventory and digest.

GitHub installation credentials remain host-side, short-lived and repository-scoped. They must be removed before guest execution and never enter the guest, source artifact, RunSpec, logs, model prompt or receipt.

## Step 3 — Authenticated run admission

The new pilot API must be additive and versioned. The M1 contract proposes /v2/runs while preserving existing V1 callers.

The user principal and runner principal are distinct. API derives workspace/project scope from authenticated principal. Client-supplied IDs are authorization inputs, never proof of authority.

Admission verifies:

- user authentication;
- project/workspace authorization;
- repository permission;
- exact source revision;
- approved profile;
- immutable policy bundle and digest;
- runner eligibility/capacity;
- idempotency key;
- request size and rate limits.

Server atomically persists:

- Run;
- RunAttempt;
- DispatchOutbox intent.

An identical idempotent retry returns the same intent. Reuse of the same key with a different body returns conflict. Failed transaction must not leave dispatch intent without Run/Attempt or vice versa.

API returns an honest admitted/queued state. It does not claim VM has started.

## Step 4 — Runner enrollment and assignment

Runner identity is a service/workload identity, not a human token or API key.

Protocol must provide:

- authenticated enrollment;
- renewable/revocable credentials;
- capability and profile advertisement;
- health/capacity reporting;
- atomic claim;
- attempt-bound lease;
- heartbeat sequence;
- fencing token/generation;
- drain behavior;
- failure and completion reporting.

A single attempt has one active runner. Stale lease/fencing token cannot continue, heartbeat or complete. A retry is a new attempt with a new sandbox identity and fresh VM. Never reuse an uncertain VM.

Assignment binds run/attempt/runner, full source identity/digest, policy digest, guest/runtime digests, approved profile, resource limits, network policy, expiry/nonce and permitted typed capabilities.

## Step 5 — Source acquisition and preparation

Runner retrieves only the admitted revision. Host-side credentials are short-lived and narrowly scoped. Source becomes an immutable inventory/artifact delivered to the guest through the approved path.

Dependency preparation is distinct from sealed execution:

- Any dependency preparation runs under a separate restricted policy.
- Toolchain and dependencies are pinned wherever possible.
- Sealed test stage uses deny-by-default egress.
- No untrusted setup script or repo config runs on host.
- Test command is structured argv, never concatenated host shell text.

Pilot guest profile remains Python + pytest with one pinned interpreter and dependency strategy. A synthetic fixture proves both pass and deterministic failure.

## Step 6 — Fresh Firecracker microVM

Before provisioning:

- Confirm Linux x86_64 and accessible KVM.
- Verify approved Firecracker/jailer versions and binary digests.
- Verify guest kernel/rootfs hashes.
- Verify resource/network enforcement prerequisites.
- Confirm runner capacity reservation.
- Reject unsupported or untrusted artifacts.

Provision:

- fresh Firecracker VM per attempt;
- fresh writable disk/workspace;
- restricted jailer/process scope;
- bounded CPU, memory, disk, PID and wall time;
- default-deny egress;
- protected metadata/private/link-local destinations;
- narrow vsock communication;
- no host mount or arbitrary host operation.

Guest handshake binds protocol version, run, attempt, sandbox, policy digest, nonce and assignment identity. Unknown, oversized, replayed, malformed, wrong-attempt or stale messages are rejected.

Host API is narrow and typed. It may include provision, status, deliver capability, graceful shutdown, force terminate, collect host lifecycle evidence and verify resources removed. It must not expose generic host shell, execute-command, Docker socket or arbitrary host filesystem functionality.

## Step 7 — Deterministic execution profile

First pilot profile:

    python-pytest@PINNED_VERSION

Freeze interpreter/runtime image digest, dependency preparation policy, exact argv, working directory, permitted env vars, timeout, CPU/memory/disk/PID limits, output caps, report schema and exit mapping.

Guest test report/logs are untrusted until host validates format and binds them to assigned attempt. A test failure is not automatically infrastructure or trust failure.

## Step 8 — Evidence collection

Evidence manifest binds:

- repository identity;
- full commit SHA;
- source inventory/digest;
- run and attempt IDs;
- project and runner identity;
- sandbox identity;
- policy digest;
- runtime/kernel/rootfs digests;
- profile/version and command identity;
- timestamps/lifecycle events;
- bounded output and test report;
- host resource observations;
- teardown check results;
- artifact hashes;
- evidence-ledger root/checkpoint where ratified contract requires it.

Evidence is scoped to exactly one attempt. Cross-run and cross-tenant references are rejected. Finalized evidence is immutable; corrections supersede, never mutate. No chain-of-thought is stored.

## Step 9 — Independent teardown

Guest cannot declare itself clean.

1. Request graceful shutdown.
2. Force terminate within bounded deadline if needed.
3. Verify VMM process exit.
4. Verify jailer/process scope termination.
5. Verify cgroup removal and emptiness.
6. Verify namespace, tap device and network rules removal.
7. Verify writable disk/workspace destruction or approved sanitization.
8. Verify vsock/listeners/sockets are gone.
9. Verify temporary capabilities and credentials expired or removed.
10. Release resource reservations only after required probes pass.

Receipt V5 design lists eight MicroVM checks: VMM exited, VM stopped, cgroups removed, netns removed, disk destroyed, sockets closed, capabilities expired and process scope empty. Map actual host probes to ratified contract exactly.

Missing, failed, unknown, throwing or unperformable required probes cannot become VERIFIED_CLEAN. Failed teardown quarantines the runner until safe recovery is proven.

## Step 10 — Signed receipt

Receipt generated only after trusted validation.

Proposed Receipt V5 binds:

- receipt/schema version;
- run/attempt/organization/project/sandbox identity;
- source provider/ref/full commit/snapshot digest;
- immutable policy digest;
- runtime/kernel/rootfs digests;
- start/end timestamps;
- execution, QA and trust outcomes;
- finding summary digest;
- evidence manifest digest;
- evidence ledger root/checkpoint/chain version;
- teardown record/verifier identity;
- non-empty limitations;
- signer identity.

DSSE-style envelope carries canonical payload bytes and Ed25519 signature. Signer remains outside guest and ordinary workload process. In-process ephemeral signing is development-only and must be labelled; production fails closed if trusted signing is unavailable.

Receipt V1–V4 verification remains compatible. Do not re-sign or rewrite legacy receipts.

## Step 11 — Offline verification

On a separate clean process/machine with networking disabled, verify:

- receipt encoding/schema;
- signature and trust key/fingerprint;
- canonical payload;
- source repository/full-SHA/snapshot binding;
- run/attempt/runner/sandbox binding;
- policy/profile/runtime/image bindings;
- evidence artifact hashes and manifest;
- evidence chain/root/checkpoint;
- teardown semantics;
- consistency of execution, QA and trust outcomes;
- limitations.

Verifier must reject tampered bytes, wrong keys, missing evidence, cross-run artifacts, incomplete teardown and inconsistent claims. Network call to control plane must not be necessary.

---

# 7. Contracts, lifecycle and outcomes

## 7.1 Canonical contract source

Current architecture proposes Python Pydantic models under packages/workflo-schema as canonical source, with generated JSON Schema and validated TypeScript mirror.

ADR-0015 remains Proposed in the formal ADR index. For this pilot, the agent uses packages/workflo-schema as the existing contract source, generates/validates mirrors, and records that choice in the Pilot Decision Log. The agent does not change the formal ADR status, and does not stop for a separate ratification request. If source evidence contradicts this choice, preserve existing behavior and document the narrowest compatible alternative. The implementation rules are:

- Python remains authored source.
- JSON Schema exports are generated.
- TypeScript mirrors are validated against exports.
- Go bindings are generated or parity-tested.
- No language independently invents a second wire contract.

## 7.2 Lifecycle proposal

ADR-0017 proposes:

    CREATED -> ADMITTED -> PROVISIONING -> SOURCE_ACQUISITION
    -> PREPARING -> EXECUTING -> EVALUATING
    -> COLLECTING_EVIDENCE -> TEARDOWN
    -> VERIFYING_TEARDOWN -> SIGNING -> COMPLETED

Failure terminals include INFRASTRUCTURE_FAILED, EXECUTION_FAILED, TEARDOWN_FAILED, ATTESTATION_FAILED and REJECTED.

Cancellation is a request while active and must lead through teardown and verification. Cancellation request is not proof that the VM stopped. For pre-provisioning cancellation, preserve the existing supported behavior; if none exists, reject or mark unsupported rather than inventing a new lifecycle edge. Record that implementation choice in the Pilot Decision Log and continue.

Only trusted control-plane/orchestrator/host authorities advance lifecycle. Guest messages are observations, not state authority.

## 7.3 Three outcomes

| Axis | Meaning | Representative values |
|---|---|---|
| Execution | Infrastructure/lifecycle result | completed, rejected, infrastructure_failed, execution_failed, teardown_failed, attestation_failed |
| QA | Declared check result | pass, fail, warn, inconclusive, not_applicable |
| Trust | Evidence/cleanup verification | verified_clean, verification_failed, cleanup_incomplete, unknown |

Clean success requires completed execution, not cancelled and verified-clean trust with all required components verified. Full pass additionally requires QA pass. Never collapse the axes into one boolean or one success field.

## 7.4 Idempotency and fencing

- Mutating submission requires idempotency key.
- Scope is derived from authenticated project/tenant.
- Request body is fingerprinted.
- Same key + same body returns original intent.
- Same key + different body conflicts.
- Retry uses new attempt and fresh sandbox.
- Lease expiry fences prior attempt before retry.
- Duplicate delivery cannot create duplicate active VMs for one attempt.

## 7.5 Stable error envelope

M1 proposal:

    {
      "error": {
        "code": "RUNNER_INELIGIBLE",
        "message": "No eligible strict runner is available for this profile.",
        "retryable": true,
        "correlation_id": "corr_..."
      }
    }

Error families include authentication/authorization, invalid request/commit, unsupported schema version, idempotency conflict, quota/rate limit, runner ineligible/revoked/no capacity, expired lease/stale attempt/invalid fencing token, profile/image/policy rejection, evidence/receipt invalid, teardown unverified and internal error.

Public errors must not include internal exception text, credential data, GitHub tokens or guest-controlled unbounded strings.

---

# 8. Authentication, identity and tenancy

## 8.1 Three separate principals

1. **Human/CLI principal:** user token from supported device authorization flow; scoped to selected project/workspace.
2. **Runner principal:** enrolled customer runner identity; credentials limited to runner lifecycle and assigned attempts.
3. **GitHub source principal:** short-lived repository-scoped acquisition credential held by host/source broker.

CLI user token must not impersonate runner. Runner must not create user runs or select another tenant's project. GitHub credential must never enter guest.

## 8.2 Authentication

Use existing supported OAuth 2.0 device authorization flow unless source audit proves it cannot satisfy pilot.

Required behavior:

- device code request and browser/user approval;
- polling interval and expiry compliance;
- pending/denied/expired states;
- access/refresh token lifecycle;
- refresh rotation and replay rejection;
- safe concurrent refresh;
- server-side revocation where supported;
- atomic local credential persistence;
- secret redaction from output/logs/errors;
- no password collection by CLI.

Use OS credential store where supported. File fallback must be restricted, atomic, explicitly disclosed and never silently called equivalent to OS vault.

Do not mix old /oauth/* credential representation with supported /v1/auth/* unless a documented migration proves compatibility.

## 8.3 Pilot tenancy

Keep pilot narrow. A personal workspace/project or one explicitly authorized project is enough for first execution if documented honestly.

Do not invent team membership/role APIs that do not exist. Wider 10–15 user and multi-organization target requires a separate membership/role matrix, PostgreSQL RLS verification and load test.

Production requirements:

- PostgreSQL, not SQLite/in-memory dispatch.
- RLS enabled and forced on tenant tables.
- Non-owner, non-superuser application role without BYPASSRLS.
- Server-side authorization for every resource.
- Transaction-local tenant context cleared on pooled connection return.
- Negative tests for guessed IDs and cross-project/tenant reads.
- Durable transactional outbox and idempotency.

---

# 9. Security and privacy requirements

## 9.1 Host/guest boundary

- Firecracker/KVM per strict attempt.
- Fresh VM and disk.
- Pinned runtime and guest artifacts.
- No generic host shell.
- No Docker socket.
- No host filesystem mount.
- No host credentials in guest.
- Typed bounded vsock protocol.
- Attempt identity, sequence, nonce and replay protection.
- Size limits and unknown-message rejection.
- CPU, memory, disk, PID, output and wall-clock bounds.
- Default-deny egress and metadata/private/link-local protection.
- Cross-VM separation.
- Fail closed on missing controls or unknown state.

## 9.2 Source and secret privacy

- Development agent may inspect Workflo repository for the approved task but must not receive production secrets or unrelated customer source.
- Workflo customer source is acquired and executed by the customer runner.
- Pilot does not upload raw source or raw logs to hosted model providers.
- No secrets in RunSpec, events, receipt, logs, guest environment or evidence bundle.
- GitHub tokens remain short-lived and host-side.
- Provider credentials never enter guest or CLI config in plaintext.
- Use synthetic repositories and secret canaries for privacy tests.

## 9.3 AI use in pilot

First Core pilot does not need an AI agent executing against customer source. Avoid this dependency until deterministic run path is trusted.

Later AI-assisted work must enforce:

- explicit customer BYOK;
- per-project and per-run consent;
- metadata-only outbound payloads;
- typed allowlisted observations;
- rejection of source code, file contents, raw logs, headers, cookies, environment variables and credentials;
- runner-side privacy broker constructing provider prompts;
- provider origin allowlist and TLS;
- output schema validation;
- deterministic ToolGateway authorization for every tool call;
- token, size, time and cost caps;
- no alternate-provider or direct-endpoint fallback on provider failure;
- no chain-of-thought storage;
- no action authorized solely by model text.

Development models are not customer inference providers.

## 9.4 Adversarial cases

Use synthetic, authorized fixtures only:

- host filesystem/process/socket access;
- Docker socket access;
- host networking and metadata egress;
- unauthorized DNS/internal-service access;
- cross-VM access;
- resource exhaustion;
- path traversal and symlink escape;
- malicious repo setup/config trying to execute on host;
- malformed/oversized/replayed vsock;
- stale capability and wrong-attempt token;
- credential canary leak;
- tenant-ID guessing/cross-project access;
- lease expiry and duplicate claim;
- cancellation and worker crash;
- teardown-probe failure;
- receipt/evidence tampering and wrong key.

Unavailable hardware makes a test BLOCKED/NOT_RUN, not passed.

---

# 10. Lean development operating model

## 10.1 One active implementation agent

Select an agent with repository access, edit/run/test capability, toolchain access and disciplined evidence reporting. Do not choose solely from benchmark scores or model marketing.

At any point:

- one active production writer;
- one active task/slice;
- one product branch or isolated worktree;
- one integration target;
- no parallel production writes.

Do not use a secondary model by default. The agent performs security-sensitive verification itself using dedicated tests, an independent verifier process, host-side evidence and offline verification. Record any residual limitation rather than waiting for a second AI reviewer.

## 10.2 Development loop

For every change:

1. Inspect existing code and tests.
2. Reproduce missing behavior or create a focused failing test.
3. Implement the smallest coherent change.
4. Run formatter/linter/type checks and unit tests for changed module.
5. Run affected integration and contract tests.
6. Run relevant CI workflow or exact workflow commands.
7. Run negative/security tests for boundary changes.
8. Inspect diff and changed-file list.
9. Record environment class: mock, local integration, real KVM or offline verification.
10. Fix failures before next slice.
11. Rerun exact failed tests and affected regression suite.
12. Update task status and evidence.

Do not accumulate a large untested branch. A dev-only walking skeleton may be runnable, but it must be labelled DEV_ONLY until real KVM passes.

## 10.3 Bounded diagnosis rule

If a failure is not understood:

- reproduce it once;
- inspect narrowest source and trace;
- try one evidence-based fix;
- if still failing, stop broad edits and write a concise diagnostic note;
- escalate architecture, security or environment blockers.

Do not make repeated speculative changes or rerun full CI on unchanged SHA without a reason.

## 10.4 Context-efficient work

Each task gets this master context once, then only:

- task objective;
- relevant source paths;
- relevant tests;
- current diff;
- last failing command/output;
- acceptance criteria.

Do not force every agent/model to ingest every repo document. Keep bounded logs and artifact references. Maintain one implementation report.

---

# 11. End-to-end implementation roadmap

## Stage 0 — Baseline and environment

**Goal:** know exactly what exists and prove development environment is usable.

1. Record branch, base SHA and git status.
2. Inspect tracked/untracked state.
3. Inventory CLI, auth endpoints, API routes, outbox, DB models, Firecracker host, guest engine, schemas, receipt writer/verifier and CI.
4. Re-run baseline tests for affected suites.
5. Install pinned Go toolchain and verify go version, go env, gofmt, go test and go vet.
6. Check for an already-authorized Linux x86_64 KVM host; if none exists, record Gate B as blocked and continue.
7. Locate/pin Firecracker, jailer, kernel and rootfs where artifacts are available.
8. Verify PostgreSQL/RLS test capability.
9. Create synthetic fixture repository with passing and failing pytest.
10. Record source-linked gaps.

Deliverable: baseline report with exact SHA, test commands/counts, Go version, KVM availability and missing artifacts.

Exit: repo build/tests work, Go toolchain works, KVM prerequisites available or precisely blocked.

## Stage 1 — Contract and interface freeze

**Goal:** settle only interfaces needed for one pilot run.

1. Reconcile RunSpec, source, policy, lifecycle, events, evidence and receipt models against current code.
2. Record pilot-specific decisions for any proposed ADR needed by this vertical path; preserve the formal ADR status unless separately changed through the repo's ADR process.
3. Preserve existing V1 wire behavior.
4. Define additive user /v2/runs submission/status/cancel semantics.
5. Define runner enrollment/claim/heartbeat/completion semantics.
6. Define host/guest message protocol and typed operation list.
7. Define launch CLI commands, JSON, errors and exit codes.
8. Pin the Python/pytest profile and runtime identity.
9. Limit receipt claims to evidence the implementation can actually produce.

Deliverable: versioned contract diff, golden request/response fixtures, lifecycle/error mapping and Pilot Decision Log. The agent owns these decisions and proceeds without a per-stage approval.

Exit: no implementation consumes guessed fields, endpoints or state transitions.

## Stage 2 — Native Go CLI walking skeleton

**Goal:** create a native executable that talks to control plane without Python.

Create minimal module under apps/workflo-cli-go:

- Go module and pinned toolchain;
- command entrypoint;
- help/version/build metadata;
- config loader and validation;
- human/JSON output;
- stable errors/exit codes;
- typed HTTP client;
- timeout/cancellation;
- request IDs/idempotency headers;
- credential-store abstraction;
- redacted diagnostics.

Start with workflo --help, workflo --version and workflo doctor. Then implement minimum auth/project/run/status/cancel/verify commands.

Doctor reports client readiness separately from strict runner eligibility. Init inspects metadata only and never runs repository code. CLI never stores raw secrets in YAML or prints tokens.

Keep apps/workflo-cli/ unchanged as compatibility reference.

Tests: Go format, go test, go vet, config, JSON golden output, cancellation, HTTP errors, credential redaction and cross-platform build smoke tests.

Exit: clean Go binary runs without Python runtime and calls approved health/auth/run APIs.

## Stage 3 — Authentication and user context

Implement device authorization, browser/no-browser flow, polling/expiry, status/whoami, access/refresh lifecycle, rotation/replay rejection, concurrent refresh protection, atomic credential storage, logout/revocation and honest error reporting.

Tests: pending, denied, expired, invalid, revoked, refresh replay, concurrent refresh, interrupted update, logout and secret canaries.

Exit: Go CLI authenticates safely and server enforces project scope.

## Stage 4 — Versioned run API and durable admission

Add only the operations needed for the pilot, following the additive M1 contract. The agent may settle the exact minimal request/response details and document them in the Pilot Decision Log. Proposed M1 API:

- POST /v2/runs
- GET /v2/runs/{run_id}
- POST /v2/runs/{run_id}/cancel
- runner enrollment/claim endpoints per the versioned pilot protocol

Inspect route registration before implementation. Preserve /v1.

Implement bearer user principal, server-derived project authorization, full source SHA validation, registered profile/policy resolution, required idempotency, transactional Run/Attempt/Outbox, status, cancellation, error envelope and PostgreSQL/RLS tests.

Exit: valid request creates exactly one durable run intent; unauthorized/altered requests are rejected; no runner starts before admission.

## Stage 5 — Runner control and source acquisition

Implement one-time/admin-authorized enrollment, runner credential and revocation, capability/profile advertisement, capacity, atomic claim, lease/heartbeat/fencing, host-side GitHub source broker, immutable source digest, credential removal before guest execution and typed assignment verification.

Use current Python host in worker/. Do not build a second Firecracker manager. Keep Go runner migration out of first proof if it adds risk without advancing end-to-end real KVM workflow.

Tests: duplicate claim, revoked runner, expired enrollment, stale lease/heartbeat, wrong tenant/attempt/digest, denied repo access, source limits, retry with new attempt.

Exit: one eligible runner claims a valid assignment, and no other runner can act on that attempt.

## Stage 6 — Real Firecracker/KVM execution

Prerequisites:

- authorized Linux x86_64 KVM host;
- accessible /dev/kvm;
- pinned Firecracker/jailer binaries;
- approved kernel/rootfs digests;
- resource-control facilities;
- network enforcement;
- synthetic source fixture;
- safe test signing key/trust anchor;
- evidence destination.

Implement host admission/capacity, artifact verification, fresh per-attempt sandbox/disk, jailer/resource setup, deny-by-default network, vsock handshake, attempt-bound capability, structured argv execution, bounded output/report, shutdown/force terminate, independent teardown and quarantine/recovery.

Tests: real boot, handshake, pytest pass/fail, forbidden host access, egress denial, resource limits, VM/guest/host crash, stale lease, cancellation, duplicate claim, teardown failure.

No Docker/bwrap/namespaces/mock substitutes.

Exit: one real KVM attempt executes pinned profile and produces independently measured teardown evidence.

## Stage 7 — Evidence, receipt and offline verification

Validate guest report as untrusted input; collect host lifecycle evidence; construct attempt-scoped manifest; bind source/policy/runtime/attempt; validate ledger according to ratified contract; validate teardown; sign only after validation; store immutable receipt/evidence; support offline verification.

Tests: valid receipt, failed test with valid trust, altered receipt/artifact, missing evidence, wrong key, cross-run evidence, incomplete teardown, dev signer refused in production and offline verification without network.

Exit: offline verifier accepts valid receipt and rejects required tamper/incomplete-trust cases.

## Stage 8 — Pilot hardening and delivery

- clean install on first supported client target;
- GitHub source authorization;
- API/outbox restart recovery;
- runner drain/revoke;
- process/VM cleanup recovery;
- PostgreSQL/RLS production-like tests;
- bounded concurrency/queue test;
- observability/redaction review;
- minimal user docs;
- SBOM/checksum/provenance where available;
- dashboard route audit; only smallest run/evidence view after CLI path stabilizes.

15 users × 3 run submissions (45 total) is a wider admission/queueing target, not a promise of 45 simultaneous VMs. Measure actual queue/capacity.

Exit: the agent assembles the evidence packet, records exact blockers/residual risks and marks PILOT_COMPLETE only when all technical acceptance checks pass. No per-stage owner acceptance is required.

---

# 12. Required test and acceptance matrix

## 12.1 Unit and contract

- CLI command/flag behavior.
- Human/JSON output golden fixtures.
- Stable error and exit codes.
- Config schema/migration.
- Credential store/redaction.
- API client timeout/cancellation.
- Python canonical schema tests.
- JSON Schema export check.
- Python/TypeScript parity.
- Go contract parity with canonical fixtures.
- Lifecycle legal/illegal transitions.
- Idempotency fingerprint.
- Lease/fencing.
- Host/guest malformed/oversize/replay.
- Evidence scope.
- Receipt schema/signature.

## 12.2 API/control plane

- User token submits/reads only authorized project runs.
- Client cannot select project solely by supplying ID.
- User token cannot impersonate runner.
- Runner cannot create user run.
- Runner cannot access another project's attempt.
- Duplicate submission returns original run.
- Same key/different body conflicts.
- Outbox survives API/dispatcher restart.
- Duplicate outbox delivery does not create duplicate active VM.
- Stale lease cannot heartbeat/complete.
- Revoked runner cannot claim.
- Cancellation does not claim termination before teardown.
- PostgreSQL RLS works under non-owner/no-BYPASSRLS role.

## 12.3 Source and guest

- Exact commit pin; branch movement after admission.
- Invalid/abbreviated commit rejected.
- Repo access denied before VM creation.
- Source digest stable for same normalized inventory.
- Symlink/path traversal rejected.
- File count/byte limits enforced.
- GitHub credentials absent from guest.
- No host execution of setup scripts.
- Exact argv test command.
- Test timeout.
- Huge stdout/stderr bounded.
- Malformed report rejected or inconclusive.
- Dependency preparation and sealed execution have separate network policies.

## 12.4 Real KVM Gate B

Required evidence:

- pinned Firecracker/jailer identities;
- pinned signed kernel/rootfs identities;
- real KVM boot;
- authenticated guest handshake;
- harmless fixture executes only in guest;
- host filesystem/process/socket/credential access denied;
- cloud metadata and unauthorized egress blocked;
- CPU/memory/disk/PID/time/output limits enforced;
- two concurrent VMs isolated;
- malformed/replayed messages rejected;
- guest/VMM/host failure handling safe;
- cancellation and force-kill deadline work;
- all required teardown probes pass;
- no orphaned process/cgroup/network/disk/socket/capability remains;
- evidence survives download/extraction and verifies independently.

Capability detection or KVM skip is not Gate B. Current worker integration tests and Linux workflow must be inspected; tests must actually run on protected KVM host.

## 12.5 Receipt

- valid signature/trust key;
- wrong key;
- altered payload;
- altered artifact;
- missing evidence;
- wrong source SHA;
- wrong attempt;
- wrong policy/runtime digest;
- wrong evidence root/checkpoint;
- missing/unknown teardown;
- cross-run/tenant reference;
- dev signer in production;
- legacy receipt v1–v4 compatibility;
- offline verification with networking disabled.

## 12.6 Evidence classification

Every test result records one class:

- MOCK_TESTED — fake/mocked dependencies only.
- LOCAL_INTEGRATION_TESTED — real local services but no real KVM boundary.
- REAL_KVM_TESTED — actual Firecracker/KVM host and guest.
- OFFLINE_VERIFIED — separate clean process/machine, network disabled.
- PILOT_COMPLETE — all technical acceptance checks pass and the evidence packet is assembled; product launch/release decisions remain separate.

Never promote a lower class into a higher class by wording.

---

# 13. Security, privacy and safety gates

## 13.1 Host/guest boundary

- Firecracker/KVM only for strict production.
- Fresh VM/disk per attempt.
- Pinned artifacts.
- No generic host shell, Docker socket or host filesystem mount.
- No host credentials in guest.
- Typed bounded vsock.
- Attempt identity, sequence, nonce and replay protections.
- Resource caps and default-deny egress.
- Metadata/private/link-local protection.
- Cross-VM separation.
- Fail closed on unknown/missing controls.

## 13.2 Source and credential custody

- Customer source is fetched/executed by customer runner.
- GitHub credentials remain short-lived and host-side.
- No raw source or raw logs to hosted models in pilot.
- No secrets in RunSpec, events, receipts, logs, guest environment or evidence.
- Provider credentials not stored plaintext in CLI config or guest.
- Synthetic canaries for leak tests.

## 13.3 AI and tool safety — later phase

No AI provider required for deterministic pilot. Later inference requires explicit BYOK, per-project/per-run consent, metadata allowlists, runner-side privacy broker, TLS/provider allowlist, schema validation, deterministic ToolGateway, budget caps and no fallback to direct/unapproved providers. Model output never grants capabilities. No chain-of-thought stored.

---

# 14. Budget and resource controls

The repository sets a USD 7.50 model/API ceiling. It excludes compute, hardware, storage, CI, subscriptions, tax and other infrastructure costs. The agent is authorized to execute within this cap without requesting per-call approval.

For the lean strategy:

- Use one implementation agent for the complete pilot.
- Do not preserve old five-vendor allocations or specialist model queues.
- Select one capable agent based on repository/tool/test performance and keep it responsible for all workstreams.
- Do not pay for independent model review; rely on automated tests and separate verification mechanisms/processes.
- Prefer deterministic tests and existing free CI.
- Working spend ceiling: USD 6.75; USD 0.75 remains owner-controlled reserve.
- Provider prices/account discounts must be verified in billing console before paid work.
- Actual usage must be metered; if not, do not make paid call.
- Ledger records actual charges, not estimates.
- Record API vs subscription quota vs included allowance.
- No subscription may be assumed unlimited or free.

Zero Workflo infrastructure budget means no Workflo-hosted execution fleet. Use customer-owned/owner-authorized KVM, customer-managed Postgres where appropriate, local evidence storage by default and customer-paid BYOK only in a later consented feature.

If no KVM host exists, develop and test software honestly but mark Gate B/M1 BLOCKED. Do not use Docker/bwrap to manufacture acceptance.

---

# 15. Risks and stop conditions

| Risk | Impact | Response |
|---|---|---|
| Go CLI absent from committed main | No native implementation available | Build minimal Go CLI required by ADR-0024; preserve Python CLI |
| Historical docs disagree | Agents may follow stale instructions | This brief governs pilot staffing; accepted ADRs still control architecture |
| ADR-0015–0021 proposed | Some formal decisions are not ratified | Adopt narrow, backward-compatible pilot decisions in a Pilot Decision Log; do not change formal ADR status or block routine implementation |
| V1 dispatch uses development executor | Durable intent is not KVM execution | Add approved versioned runner bridge; preserve V1 |
| Runner APIs absent/incomplete | No authenticated customer runner handoff | Implement only approved M1 protocol |
| No KVM host | Real isolation cannot be proven | Block Gate B; secure authorized host |
| Go runner migration expands scope | Simultaneous client/host rewrite increases risk | Use Python host first; migrate after proven path |
| Receipt writer differs from production trust | Dev receipt could be overclaimed | Bind production receipt only after validation and teardown |
| Source/provider leakage | Privacy violation | Disable hosted inference in pilot |
| RLS not proven | Tenant exposure | PostgreSQL non-owner RLS tests |
| Budget exhausted | Pilot stops early | Track actual charges; preserve reserve |
| Dashboard distracts from core | Visual polish masks missing execution | Delay feature expansion until CLI-to-receipt works |

Stop when:

- code conflicts with accepted ADR;
- implementation widens host capability or secret scope;
- schema/receipt/lifecycle semantics are unclear: choose a backward-compatible fail-closed interpretation, record the decision and continue; block only the affected capability if no safe implementation exists;
- a mandatory test is being softened to pass;
- KVM unavailable but simulated acceptance is proposed;
- source/credentials leave approved boundary;
- multiple production writers begin modifying same path;
- test result cannot be reproduced;
- paid call cannot be metered or breaches budget.

Do not ask routine approval questions. Record the unresolved choice, choose the safest reversible option and continue. If an essential external prerequisite is unavailable, report it as BLOCKED and continue all unrelated work.

---

# 16. Implementation reporting

Keep the task record compact:

    Task ID:
    Objective:
    Base SHA:
    Single active implementation agent/model:
    Former specialist duties absorbed (architecture / CLI / API / runner / security / dashboard QA):
    Pilot Decision Log entries added:
    Allowed paths:
    No-touch paths:
    Relevant ADR/contract:
    Dependencies:
    Acceptance tests:
    Stop conditions:
    Current status:
    Result SHA:
    Changed files:
    Commands run:
    Pass / fail / skip / blocked / not-run:
    Environment class:
    Evidence artifacts and hashes:
    Remaining defects:
    Budget used / remaining:

Use statuses:

- NOT_STARTED
- IN_PROGRESS
- IMPLEMENTED_UNVERIFIED
- MOCK_TESTED
- LOCAL_INTEGRATION_TESTED
- REAL_KVM_TESTED
- OFFLINE_VERIFIED
- ACCEPTED
- BLOCKED
- NOT_IMPLEMENTED

“Done” is not an acceptable status without an acceptance result.

Do not commit secrets, customer data, generated binaries, local DB files, VM images, caches or temporary source archives. The agent may commit/push its task branch and create/update the PR without step-by-step approval. Do not merge to main, publish a release, deploy or alter production systems under this standing engineering mandate.

---

# 17. Immediate development start sequence

1. **Freeze checkout:** fetch main, record exact SHA and git status. Use committed repository as source of truth; do not wait for untracked Go files.
2. **Baseline tests:** inspect actual workflow commands; run CLI, control-plane, worker, schema and relevant contract suites; record pass/fail/skip counts.
3. **Install Go:** install pinned toolchain; verify compiler, formatter, vet and test commands.
4. **Contract freeze:** review M1 API proposal; make and log the minimal backward-compatible pilot decisions; preserve V1; create golden fixtures. Do not wait for owner approval.
5. **Build native CLI:** create minimal Go module in apps/workflo-cli-go; keep Python CLI unchanged.
6. **Connect auth and run admission:** implement the minimal versioned /v2 user flow and durable idempotent Run/Attempt/Outbox; document contract decisions as you go.
7. **Connect one runner:** reuse existing Python host under worker; add minimum enrollment/claim/lease/heartbeat path.
8. **Prove real KVM:** pin Firecracker/jailer/kernel/rootfs; run passing and failing pytest fixture in fresh microVM; verify boundaries and teardown. If no host, report blocker.
9. **Complete evidence/receipt:** validate manifest, teardown, signer and offline verification; run tamper tests.
10. **Pilot completion:** clean environment, complete end-to-end run, record limitations and produce the evidence packet. Mark PILOT_COMPLETE when all technical checks pass; otherwise mark the exact blocker. Do not pause for an approval meeting.
11. **Expand later:** runner Go migration, other languages, deep/security AI, dashboard, package publishing and team features only after first trust path is proven.

---

# 18. Pilot acceptance criteria

The engineering pilot is PILOT_COMPLETE when all of these technical conditions pass. This is an evidence-based delivery status, not an owner approval checkpoint:

1. Native Go CLI builds/runs without Python or Node execution runtime.
2. User authentication succeeds and credentials are safely stored/redacted.
3. Source is pinned to exact full commit SHA.
4. User/project authorization is server-enforced.
5. Run admission is idempotent and durable.
6. Runner is enrolled/authenticated separately from user.
7. Attempt claim/lease/fencing prevents duplicate or stale execution.
8. Runner obtains correct source without exposing credentials to guest.
9. Fresh Firecracker/KVM microVM is provisioned.
10. Pinned Python/pytest profile runs inside guest.
11. Resource and network boundaries are verified on real host.
12. Evidence binds source, policy, runtime and attempt.
13. Host-side teardown is independently verified.
14. Signed receipt is produced only after required validation.
15. Offline verification succeeds on separate clean process/machine.
16. Tampered evidence, wrong key and incomplete teardown are rejected.
17. V1 and legacy receipt compatibility tests remain green.
18. No unresolved critical/high security/privacy finding remains; any unresolved item is explicitly BLOCKED and cannot be represented as safe.
19. Model/API charges are reconciled against cap.
20. Complete evidence packet, test outputs, limitations and decision log are assembled automatically. No separate owner approval is required to complete the engineering work.

If KVM, teardown, signer or offline verification is unavailable, the affected criterion and the real-KVM pilot remain BLOCKED. Continue all other tasks that do not depend on the missing prerequisite and provide the exact evidence needed to close it. A separate owner approval is not a substitute for the missing environment.

Not required for pilot acceptance: four language profiles, full team/membership admin, public package publishing, hosted fleet, complete dashboard, deep AI testing, broad security testing, autonomous remediation, public GA claims or a fixed calendar deadline.

---

# 19. Original source documents and traceability

This section maps the source repository material used to create this master brief. Original files remain available; consult them for detail when a work item requires it. Do not re-ingest every document for every task.

## 19.1 Product identity and repository boundaries

- AGENTS.md — repository instructions; now points to this pilot brief.
- PRODUCT_BOUNDARIES.md — active/supporting/legacy/quarantine classification and Workflo vs Cortex boundaries.
- PROJECT_DESCRIPTION.md — historical product summary; use product boundary and accepted ADRs where wording differs.
- README.md — current product overview and navigation.
- SECURITY.md — vulnerability disclosure and security policy.
- CONTRIBUTING.md — contribution workflow.

## 19.2 Agent workspace and delivery planning

- docs/agent-workspace/README.md — former five-model delivery context; historical for model staffing, reference for product sequence.
- docs/agent-workspace/AGENT-OPERATING-MODEL.md — former one-implementer/four-verifier policy; model allocation superseded for pilot.
- docs/agent-workspace/AGENT-DEPENDENCY-MATRIX.md — former specialist handoff matrix; interface reference only.
- docs/agent-workspace/BUDGET-7-50-EXECUTION-PLAN.md — USD 7.50 ceiling; previous model allocations superseded by lean allocation.
- docs/agent-workspace/DELIVERY-ROADMAP.md — former 25-day plan; no fixed deadline overrides real gates.
- docs/agent-workspace/QUALITY-RELEASE-GATES.md — detailed install, CLI, connector, KVM, security, privacy, tenancy, load and release requirements.
- docs/agent-workspace/REPOSITORY-STRUCTURE.md — code ownership, incremental migration, source paths and Git discipline.
- docs/agent-workspace/MODEL-BENCHMARK-ROUTING.md — historical model routing research; no mandatory model choice.
- docs/agent-workspace/MODEL-CALIBRATION-PROTOCOL.md and model-calibration-results.md — optional evaluation method and usage ledger; no calibration is implied without recorded evidence.
- docs/agent-workspace/agents/ — prior model-specific instructions; only consult for specific verification tasks after re-scoping.

## 19.3 Product specifications and contracts

- docs/agent-workspace/MILESTONE-01-NATIVE-CLI-FIRECRACKER-RECEIPT.md — first end-to-end acceptance target.
- docs/agent-workspace/API-CONTRACT-FREEZE-M1.md — V1 audit, proposed V2 API and runner protocol.
- docs/agent-workspace/CLI-PRODUCT-SPEC.md — commands, flags, output, config, profiles and packaging.
- docs/agent-workspace/PRODUCT-ARCHITECTURE.md — client/control/runner/guest planes and data flows.
- docs/agent-workspace/API-WEB-CONTRACTS.md — API and future dashboard mappings.
- docs/agent-workspace/DASHBOARD-DESIGN-SYSTEM-PREPARATION.md — design preparation; feature implementation remains gated.

## 19.4 Architecture decisions

- docs/adr/README.md — ADR index and current status.
- ADR-0015 — canonical contract source.
- ADR-0016 — canonical JSON and evidence chain.
- ADR-0017 — lifecycle and three outcomes.
- ADR-0018 — Receipt V5 and isolated signer.
- ADR-0019 — policy admission.
- ADR-0020 — event, finding and evidence contracts.
- ADR-0021 — patch proposal/approval protocol.
- ADR-0022 — Firecracker/KVM boundary (Accepted).
- ADR-0023 — agent runtime/capability contracts.
- ADR-0024 — native Go CLI and incremental Go runner migration (Accepted).

## 19.5 Architecture, threat and implementation references

- docs/architecture/WORKFLO_MVP_ARCHITECTURE_V1.md
- docs/architecture/WORKFLO_MVP_ENGINEERING_BACKLOG_V1.md
- docs/architecture/WORKFLO_THREAT_MODEL_V1.md
- docs/implementation/AGENTIC_EXECUTION_PHASE_PLAN_V1.md — later agentic expansion; not needed for deterministic Core pilot.
- docs/implementation/PHASE_B_MICROVM_WORKER_GATE_B_PLAN.md — detailed Firecracker implementation and adversarial requirements.
- docs/implementation/BLUEPRINT_STATUS.md — historical audit at its own recorded date/base; not current main evidence.
- docs/reconciliation/PHASE_0_WORKFLO_TRUST.md — historical source/ownership/privacy reconciliation; revalidate its findings.
- docs/reconciliation/PHASE_1_LOCAL_PROOF.md — namespace/development receipt walkthrough; not real KVM acceptance.

## 19.6 API, setup, product and operational references

- docs/api.md and docs/api_contract.md — current API descriptions and compatibility.
- docs/security-invariants.md — compact security requirements.
- docs/policy.md — policy model reference.
- docs/locked-manifests.md — compatibility/manifest reference.
- docs/architecture.md — architecture overview.
- docs/setup.md and docs/install.md — local setup and installation.
- docs/tutorial.md and docs/validation.md — developer usage and validation.
- docs/DEMO.md, docs/demo_script.md and docs/demo_video_script.md — demo material.
- docs/connectors.md — connector notes.
- docs/benchmark.md — benchmark methodology.
- docs/workflo/microvm_slice.md and docs/workflo/sandbox_contract.md — sandbox contract and microVM slice.
- docs/release/ — later release/deployment runbooks.
- docs/business/, docs/blog/ and docs/voice-agent/ — business, content and voice work; not required pilot context.

Historical blueprint and business documents may inform future phases, but they are not required input for every pilot task. Re-open a specific source when it becomes relevant; the single implementation agent decides when that context is needed without seeking a new approval.

---

# 20. Final operating instruction

Build one complete trusted workflow using one autonomous implementation agent. The agent performs all former specialist-agent responsibilities itself: architecture, implementation, CLI, API, runner, source integration, security/privacy engineering, adversarial QA, browser/dashboard QA when scheduled, integration, regression, evidence and release-readiness reporting. Use existing Python backend, worker and guest foundations wherever they satisfy accepted contracts. Add the native Go CLI as required by ADR-0024. Do not migrate runner, dashboard, inference stack and all language profiles simultaneously.

The owner has already authorized the normal engineering work. Do not ask for approval at each phase, task, code change, test run, bug fix or technical decision. Choose safe, compatible defaults, record assumptions in the Pilot Decision Log, and proceed. Only genuine external blockers or actions outside this mandate are reported as blocked; they must not stop unrelated work.

Every increment must compile, run focused tests and preserve prior behavior. Every security boundary must be tested. Every skipped or unavailable gate stays visible. The pilot is technically complete only when a pinned source revision runs inside a real Firecracker/KVM microVM, the host independently verifies teardown, the receipt is signed from validated evidence, and an offline verifier accepts the result. No second AI model is required; independence comes from the verifier process, host-side evidence and clean offline verification.

**Optimize for delivery of the first reproducible end-to-end proof—not the number of models, approval checkpoints, plans or parallel workstreams.**
