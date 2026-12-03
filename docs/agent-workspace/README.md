# Workflo Agent Workspace — CLI-First Enterprise Delivery Programme

> **Staffing superseded — owner decision PILOT-007 (30 November 2026).** The single production implementation agent is the Codex CLI agent defined in `docs/pilot/EXECUTION-RUNBOOK.md`; ChatGPT (GPT-6) is the review-only independent reviewer. Model names, implementer/verifier assignments, per-model budgets and per-model write scopes in this document are historical and must not be used to dispatch work. Technical requirements, security rules, gates and acceptance criteria remain in force as scheduled by `docs/pilot/IMPLEMENTATION-MASTER-PLAN.md`.

**Planning baseline:** 29 November 2026  
**Release model:** quality-gated technical beta; no calendar-driven production cutover  
**Repository:** Kshitij-Tripathi87/workflo  
**Agents:** Claude Sonnet 5.5, DeepSeek V4.1 Flash-1017, Gemini 4 Hydrogen, GLM-5.3 Flash, MiniMax M3.1 Flash  
**Model spend ceiling:** USD 7.50 total, governed by [the budget execution plan](BUDGET-7-50-EXECUTION-PLAN.md)

This is the single source of truth for assigning five development/verification agents to Workflo engineering. Sonnet 5.5 is the sole production implementation model; the other four models independently verify its work. These agents are not Workflo customer-facing inference providers and must never be inserted into the product's customer inference configuration.

## 1. Owner decisions captured

The plan incorporates the following approved discovery answers:

| Decision | Selected direction |
|---|---|
| Initial load | 10–15 concurrent users, each able to submit multiple runs |
| Execution placement | Both customer-controlled and future hosted; customer-controlled is the default |
| CLI/runtime implementation | Go for native CLI and incremental customer-runner host migration (accepted ADR-0024) |
| Client OS | Linux, macOS and Windows |
| Initial language ecosystems | Python, Node.js, Go and Java |
| Customer inference | Customer BYOK APIs; hosted prompts are metadata-only and require explicit consent |
| Test capabilities | Core, deep AI-assisted and security testing, with separate gates |
| Source integration | GitHub, including private repositories and PR checks |
| Web schedule | API contracts and design now; substantial web implementation after CLI/sandbox acceptance |
| Identity | Individual developers and organization/team workspaces |
| Infrastructure budget | Zero Workflo infrastructure budget; customer-owned compute and BYOK |
| Release date | No fixed deadline; launch only after all required quality/security gates |

Any change to these decisions requires an explicit owner decision and a recorded ADR or plan revision.

## 2. Product definition

Workflo verifies software changes against an exact repository revision and declared policy. It executes approved checks in a controlled environment, records bounded evidence, independently verifies teardown and creates an independently verifiable signed receipt.

Its outputs keep three questions separate:

1. **Execution:** did the run complete correctly as an infrastructure operation?
2. **QA:** what did the checks establish about the software?
3. **Trust:** was the execution/evidence/teardown process verified?

A verified test failure can be a valid QA finding. A passing test with incomplete teardown is not a trustworthy successful run.

## 3. The launch workflow

The first complete product workflow must be:

1. Install the native Workflo CLI.
2. Run workflo --help and get discoverable commands and examples.
3. Authenticate as an individual or select an organization/workspace.
4. Initialize or select a project.
5. Connect GitHub or use a local repository.
6. Resolve an exact full commit SHA and a versioned run policy.
7. Run workflo doctor and determine whether the machine is an eligible strict runner or a client that must use a remote customer-owned runner.
8. Submit a run with an idempotency key.
9. Admit it through the control plane and assign it to an eligible customer runner.
10. Provision a fresh Firecracker/KVM microVM for the attempt.
11. Acquire the exact source snapshot and prepare dependencies in a separately constrained preparation stage.
12. Execute core tests, deep AI-assisted checks and security checks as separately authorized stages.
13. Collect evidence and classify execution, QA and trust outcomes separately.
14. Independently verify teardown.
15. Sign a receipt only after the relevant trust checks pass.
16. Verify the receipt locally/offline.
17. Publish a GitHub commit/PR check only when the installation has the required narrowly scoped permission.
18. Later, present the same actual run, timeline and evidence through the web app.

The first release must make this flow reliable before expanding to more integrations or autonomous write actions.

## 4. Model assignment: one implementer, four independent verifiers

This owner-directed split replaces the earlier multi-implementation workstreams. It is designed to prevent parallel production patches, duplicated design work and repeated repository-wide context ingestion.

| Agent | Primary responsibility | Write authority |
|---|---|---|
| **Claude Sonnet 5.5** | Sole production implementation: architecture redesign, Go CLI, control-plane, runner, evidence/receipt, packaging and dashboard when gated | Production code only through a READY task contract; $6.00 cap |
| **DeepSeek V4.1 Flash-1017** | CLI, runner, lifecycle and real-KVM verification | Reserved tests/fixtures/findings only; $0.18 cap, off-peak |
| **GLM-5.3 Flash** | API/CLI contract, connector compatibility and distribution verification | Reserved contract/golden/package tests only; $0.15 cap |
| **Gemini 4 Hydrogen** | Dashboard browser journeys, accessibility, UX-state and visual verification | Reserved browser tests/fixtures/findings only; $0.20 cap |
| **MiniMax M3.1 Flash** | Security, privacy, tenant-isolation and adversarial verification | Reserved security tests/synthetic fixtures/findings only; $0.22 cap |

Sonnet owns every production fix. A verifier must not modify the feature it is assessing. Each finding must identify the tested SHA, reproduction command, expected/actual behavior and evidence. Sonnet then makes a minimal repair, and the original verifier reruns it. The remaining $0.75 is reserved and cannot be spent without explicit owner approval. All five budgets and token ceilings are specified in [BUDGET-7-50-EXECUTION-PLAN.md](BUDGET-7-50-EXECUTION-PLAN.md).

Published benchmark results remain useful routing evidence, but they do not override this owner-directed allocation or establish Workflo-specific correctness. See [Model benchmark analysis](MODEL-BENCHMARK-ROUTING.md) and [the role-specific calibration protocol](MODEL-CALIBRATION-PROTOCOL.md).

## 5. Accepted architecture choice: Go for the native CLI and incremental runner migration

**Go is accepted by ADR-0024; it is no longer a Rust-versus-Go open question.**

Reasons:

- Produces native executables for Linux, macOS and Windows from one codebase.
- Simple release matrix and cross-compilation.
- Strong standard library for HTTP, TLS, processes, filesystem and concurrency.
- Faster migration path for the current team than a simultaneous Rust rewrite.
- Mature CLI, testing, profiling and packaging ecosystem.
- Garbage-collected memory-safe language by default; OS/KVM/Firecracker controls—not language choice—remain the primary sandbox boundary.

Go is accepted for:
- the native workflo CLI;
- customer runner daemon/agent;
- host-side Firecracker lifecycle control and protocol client;
- shared Go protocol/policy bindings generated from canonical schemas where appropriate.

Do **not** rewrite every existing Python test adapter, framework plugin or guest test engine at once. Preserve the existing Python execution path as a compatibility/reference implementation while the Go CLI and runner are delivered in vertical slices. Migrate a component only after contract parity and real integration evidence. No big-bang rewrite and no second parallel production sandbox.

## 6. Strict platform truth

Cross-platform **CLI installation** is not the same as cross-platform strict **sandbox execution**.

| Platform | CLI client | Strict local runner | Launch behavior |
|---|---|---|---|
| Linux x86_64 with KVM | Yes | Yes, only after Gate B passes | Primary customer-owned strict runner |
| Linux ARM64 with KVM | Yes | Conditional on tested Firecracker/guest artifacts | Enable only after hardware/architecture acceptance |
| macOS Apple Silicon/Intel | Yes | Not Firecracker/KVM under the current ADR | CLI connects to customer-owned Linux KVM runner; local dev mode must be labelled non-strict |
| Windows x64 | Yes | Not Firecracker/KVM under the current ADR | CLI connects to customer-owned Linux KVM runner; WSL2/dev mode is not strict production isolation |
| Windows ARM64 | Conditional | No launch claim | Support only after the binary and integration matrix passes |

Do not promise strict local execution on macOS or Windows merely because the binary installs there. Do not call Docker, WSL2 or bubblewrap equivalent to the approved Firecracker boundary. If local strict execution on these platforms is later required, create a separate architecture/security ADR for the native hypervisor and prove its boundary independently.

## 7. Customer-owned and hosted execution

- **Launch default:** customer-controlled Linux/KVM runner, enrolled to the Workflo control plane using short-lived identity.
- **Hosted architecture:** define the runner abstraction and API contract now, but do not operate a Workflo-funded fleet under the zero-budget constraint.
- **Future hosted offering:** enable only when infrastructure funding, isolation operations, monitoring, incident response and cost model exist.
- Customer compute is customer-funded. BYOK provider usage is customer-funded.
- The product must expose where a run executed and which runtime profile was used.

## 8. Multi-user and scale target

The product must be designed for 10–15 concurrent authenticated users, each submitting multiple runs.

The control plane must safely handle bursts without losing or duplicating run intent. The initial load-test scenario is 15 concurrent user sessions, each submitting 3 run requests in a short burst (45 submissions). This is an admission/queueing scenario, **not** a promise to execute 45 microVMs simultaneously.

Execution concurrency is capacity-based:
- runners advertise CPU, memory, disk and supported profile capacity;
- admission reserves capacity before provisioning;
- organization/project/user quotas bound noisy tenants;
- fair scheduling prevents one organization monopolizing a runner;
- excess work queues with visible state and cancellation;
- no fixed concurrency number is advertised before measured runner benchmarks.

## 9. Work sequence

### Phase 0 — Architecture and calibration
- Freeze product boundaries and protocol versions.
- Create the Go architecture proposal and decide the migration seam.
- Audit existing CLI, npm shim, Python host, worker, schemas, FastAPI control plane and Next.js shell.
- Run a same-repository benchmark calibration across all five agents.
- Prepare threat model, API contract and UI journeys.

### Phase 1 — Native CLI and connector foundation
- Build the Go workflo binary and stable command tree.
- Add auth/config, doctor, init, project selection, source resolution and run submission.
- Build GitHub App workflow and local repository connector.
- Replace Python-dependent npm installation with signed native binary packages.
- Keep old Python CLI available for parity comparisons; do not publish a misleading package.

### Phase 2 — Runner and sandbox
- Complete the Go runner/host lifecycle behind the existing typed assignment contract.
- Complete Firecracker/KVM boot, resource/network isolation, guest protocol and independent teardown.
- Build reproducible guest images and four language profiles.
- Prove run lifecycle end-to-end with deterministic tests.

### Phase 3 — Deep AI and security
- Build BYOK provider boundary with explicit per-run consent and allowlisted metadata.
- Block direct source-bearing hosted calls.
- Add structured planner and governed ToolGateway.
- Add core/deep/security stage gates and adversarial tests.
- Enable AI only after real privacy/model acceptance passes.

### Phase 4 — Web application
- Implement the dashboard after CLI and runner contracts stabilize.
- Reuse the same APIs and outcome contracts as the CLI.
- Implement projects, runs, runner management, evidence/receipt, settings, integrations, teams and audit.
- Prove tenant and role isolation.

### Phase 5 — Beta acceptance
- Cross-platform install test.
- 15-user/45-submission burst test.
- KVM Gate B.
- Four-language test matrix.
- GitHub private repo/PR-check flow.
- Inference privacy/BYOK gate.
- Tenant/RLS/runner recovery/chaos gate.
- Signed release provenance and SBOM.
- Clean-machine end-to-end pilot.

## 10. Active agent runbooks

- [Sonnet 5.5 — sole production implementation lead](agents/05-sonnet-5-5-implementation-lead.md)
- [DeepSeek — CLI, runner and real-KVM V&V](agents/01-deepseek-cli-runner-vv.md)
- [GLM — API/CLI contract and distribution V&V](agents/02-glm-contract-distribution-vv.md)
- [MiniMax — security/privacy/adversarial V&V](agents/03-minimax-security-privacy-vv.md)
- [Gemini — dashboard/browser/accessibility V&V](agents/04-gemini-dashboard-browser-vv.md)

The former model-specific implementation runbooks have been reduced to superseded pointers. Do not dispatch implementation under those historical runbooks.

Shared execution documents:
- [Product architecture](PRODUCT-ARCHITECTURE.md)
- [Workspace and repository restructuring](REPOSITORY-STRUCTURE.md)
- [CLI product specification](CLI-PRODUCT-SPEC.md)
- [API and web contract plan](API-WEB-CONTRACTS.md)
- [Quality, security and release acceptance](QUALITY-RELEASE-GATES.md)
- [Agent operating model](AGENT-OPERATING-MODEL.md)

## 11. Non-negotiable engineering rules

1. No source code reaches a hosted provider through the metadata-only inference profile.
2. BYOK does not mean a provider is authorized to receive source code.
3. No direct model call may bypass the approved privacy gateway in strict mode.
4. No shell/tool action is authorized solely because an LLM asked for it.
5. Firecracker/KVM is the only strict production execution boundary until a new ADR is accepted and proven.
6. No strict-to-development fallback.
7. No guest access to host shell, Docker socket, credentials or host filesystem.
8. No receipt claims verified trust without independent teardown/evidence verification.
9. No tenant or organization scope is trusted from client-supplied IDs alone.
10. No feature is done because an agent says it is done; acceptance tests and review must pass.
11. No coding agent merges to main, deploys production or changes production secrets.
12. The five development models are not customer inference providers.

## 12. Definition of release-ready

A clean supported client installation can authenticate, connect a GitHub private repository or local repository, pin a full SHA, submit a policy-bound run, route it to an eligible customer-owned Linux/KVM runner, execute the requested core/deep/security profiles inside a fresh Firecracker microVM, collect evidence, verify teardown independently, produce a signed receipt, verify it offline and expose the same result through the web API/dashboard.

Any capability without real evidence remains disabled or labelled experimental. The owner makes the final release decision.

## 13. Documents and navigation

### Architecture and shared contracts
- [Model benchmark and task routing](MODEL-BENCHMARK-ROUTING.md)
- [Product architecture](PRODUCT-ARCHITECTURE.md)
- [Repository restructuring and worktrees](REPOSITORY-STRUCTURE.md)
- [CLI product specification](CLI-PRODUCT-SPEC.md)
- [API and web contract plan](API-WEB-CONTRACTS.md)

### Delivery and governance
- [Dependency-driven delivery roadmap](DELIVERY-ROADMAP.md)
- [Quality, security and release gates](QUALITY-RELEASE-GATES.md)
- [Agent operating model](AGENT-OPERATING-MODEL.md)
- [Workflo-specific model calibration protocol](MODEL-CALIBRATION-PROTOCOL.md)

### Five active runbooks
- [Sonnet 5.5 — production implementation](agents/05-sonnet-5-5-implementation-lead.md)
- [DeepSeek — systems V&V](agents/01-deepseek-cli-runner-vv.md)
- [GLM — contract/distribution V&V](agents/02-glm-contract-distribution-vv.md)
- [Gemini — browser/accessibility V&V](agents/04-gemini-dashboard-browser-vv.md)
- [MiniMax — security/privacy V&V](agents/03-minimax-security-privacy-vv.md)
- [Budget and execution plan](BUDGET-7-50-EXECUTION-PLAN.md)

## 14. Agent branch policy

No implementation branch is considered active merely because an old branch name exists. Create one isolated Sonnet implementation branch per READY production task and separate test-only branches/worktrees for each verifier. Every branch must record the exact base SHA, task ID and path allowlist. Historical DeepSeek/GLM/MiniMax/Gemini/GPT-6 implementation branches are superseded; do not continue them as production workstreams.
## API and dashboard preparation

- [M1 control-plane API contract audit and freeze proposal](API-CONTRACT-FREEZE-M1.md)
- [Dashboard design-system preparation brief](DASHBOARD-DESIGN-SYSTEM-PREPARATION.md)

## First execution milestone

- [Milestone 1 — Native CLI → Firecracker/KVM → independently verified receipt](MILESTONE-01-NATIVE-CLI-FIRECRACKER-RECEIPT.md)
- [Model calibration result ledger](model-calibration-results.md)
- Accepted Go language decision: [ADR-0024](../adr/ADR-0024-native-go-cli-and-runner.md)
- Local agent worktree bootstrap: [Bash](../../scripts/dev/bootstrap-agent-worktrees.sh) · [PowerShell](../../scripts/dev/bootstrap-agent-worktrees.ps1)


## 15. Budgeted operating model — revision 3

The $7.50 cap and all role-specific restrictions are defined in [BUDGET-7-50-EXECUTION-PLAN.md](BUDGET-7-50-EXECUTION-PLAN.md). The active runbooks are one Sonnet production implementation runbook and four independent V&V runbooks. The dependency matrix and operating model enforce one production-code writer and segregated test-only paths.

- [Sonnet 5.5 — production implementation lead](agents/05-sonnet-5-5-implementation-lead.md)
- [DeepSeek — CLI/runner V&V](agents/01-deepseek-cli-runner-vv.md)
- [GLM — contract/distribution V&V](agents/02-glm-contract-distribution-vv.md)
- [Gemini — dashboard/browser V&V](agents/04-gemini-dashboard-browser-vv.md)
- [MiniMax — security/privacy V&V](agents/03-minimax-security-privacy-vv.md)
- [Dependency and handoff matrix](AGENT-DEPENDENCY-MATRIX.md)

**Source-of-truth rule:** the `docs/agent-workspace/` folder is authoritative. The older root-level `agent-workspace/` folder is retained only for backwards-compatible links and points to these canonical documents. Accepted ADR-0024 controls the language choice; old references to a Rust recommendation are superseded.

A model must not start implementation simply because a work package appears in a runbook. It must first receive a READY task contract with an immutable base SHA, exact path allowlist, reviewer, dependencies and executable acceptance criteria.
