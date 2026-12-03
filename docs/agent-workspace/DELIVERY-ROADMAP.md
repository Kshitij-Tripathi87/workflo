# Workflo Delivery Roadmap — $7.50 Budget, M1-First, V&V-Gated

> **Staffing superseded — owner decision PILOT-007 (30 November 2026).** The single production implementation agent is the Codex CLI agent defined in `docs/pilot/EXECUTION-RUNBOOK.md`; ChatGPT (GPT-6) is the review-only independent reviewer. Model names, implementer/verifier assignments, per-model budgets and per-model write scopes in this document are historical and must not be used to dispatch work. Technical requirements, security rules, gates and acceptance criteria remain in force as scheduled by `docs/pilot/IMPLEMENTATION-MASTER-PLAN.md`.

**Planning date:** 29 November 2026  
**Budget:** $7.50 total model spend ceiling  
**Production implementation:** Sonnet 5.5  
**Verification:** DeepSeek, GLM, Gemini and MiniMax  
**Schedule:** 25 planning days, conditional on required customer-owned KVM availability

## 1. Release posture

This is an execution sequence, not permission to bypass gates. The first target is the smallest complete M1 vertical path: Go CLI → approved API → customer runner → real Firecracker/KVM → evidence → independent teardown → signed receipt → offline verification.

The whole long-term Workflo vision cannot be claimed complete merely because the $7.50 model allowance is consumed. Four language profiles, full Deep AI, full Security mode, complete team management and a feature-complete dashboard remain later scope unless separately accepted and funded.

## 2. 25-day sequence

### Phase 0 — Budget and source baseline (Day 0–1)
**Owner:** human + Sonnet; verifiers prepare their test-only harnesses  
**Budget:** Sonnet S0, maximum $0.40

- Create provider-specific ledgers and verify actual usage metering.
- Set dedicated Sonnet workspace/key and provider spend controls.
- Confirm current main SHA, existing Go/legacy Python paths, APIs, worker and Firecracker code.
- Confirm no website code is being reintroduced.
- Record dashboard's actual implemented routes and API dependencies.
- Produce source-linked current-state gap report.

**Exit:** task plan, file allowlists, environment prerequisites and budgets are explicit.

### Phase 1 — Contract freeze and command plan (Day 2)
**Owner:** Sonnet; GLM and DeepSeek consume/verify  
**Budget:** Sonnet S1, maximum $0.50

- Map legacy Python CLI behavior to native Go commands.
- Freeze the M1 RunSpec/API/runner/receipt delta proposal.
- Document present V1 APIs vs missing M1 APIs.
- Approve only the fields/endpoints needed for the M1 vertical.
- Create golden command/API examples.

**Exit:** human owner accepts interface deltas; no coding against guessed API.

### Phase 2 — Go CLI foundation (Days 3–5)
**Owner:** Sonnet  
**Budget:** part of S2

- Native entry point, version/help and build metadata.
- Typed config and safe credential abstraction.
- TTY/JSON output, error categories and exit codes.
- API transport, request IDs, timeouts and cancellation.
- Preserve the Python CLI as reference; no source-tree removal.

**Exit:** Linux build plus unit/contract tests; CLI runs without Python runtime.

### Phase 3 — CLI workflow and M1 control-plane bridge (Days 6–8)
**Owner:** Sonnet; GLM verifies contract mapping  
**Budget:** remainder of S2 and start of S3

- Auth/session and workspace/project context for the accepted flow.
- Repository selection and exact full SHA.
- Dry-run validation and policy-bound run submission.
- Idempotency, status, logs, cancellation and evidence references where APIs exist.
- Add only required additive FastAPI/API endpoints; do not claim complete team/RBAC APIs.

**Exit:** contract and local integration tests pass; no token/source leak.

### Phase 4 — Runner protocol and lifecycle (Days 9–11)
**Owner:** Sonnet; DeepSeek verifies  
**Budget:** part of S3

- Runner enrollment, claim, lease and heartbeat against approved interfaces.
- Attempt fencing, cancellation and restart/recovery behavior.
- Typed host/guest protocol with replay/size/identity bounds.
- Keep Python Firecracker implementation as the behavioral baseline until parity is proven.

**Exit:** protocol and integration tests pass; no generic host shell capability.

### Phase 5 — Firecracker/KVM vertical integration (Days 12–14)
**Owner:** Sonnet; DeepSeek + MiniMax verify  
**Budget:** remainder of S3

- Pinned Firecracker/jailer and guest artifacts.
- Fresh VM for every attempt.
- Bounded resource and egress enforcement.
- Guest execution of the one pinned Python/pytest profile.
- Fail closed on absent KVM or failed teardown.

**Exit:** a real KVM run is possible. If no authorized KVM host/artifacts exist, mark BLOCKED and do not substitute namespaces.

### Phase 6 — Evidence and offline receipt (Days 15–16)
**Owner:** Sonnet; DeepSeek + MiniMax verify  
**Budget:** S4, maximum $0.70

- Bind full source SHA, policy digest, runner/runtime/guest identity and attempt.
- Collect bounded evidence with source-of-truth classification.
- Independently verify host teardown.
- Sign only after trust checks pass.
- Run offline verification on a separate process/machine.
- Preserve old receipt compatibility.

**Exit:** complete happy path and required tamper/failure negative cases.

### Phase 7 — Distribution and compatibility (Day 17)
**Owner:** Sonnet; GLM verifies  
**Budget:** part of S5

- Approved native build targets and metadata.
- Checksums and release manifest.
- npm/pnpm/Bun wrapper compatibility only where supported.
- Clean install, upgrade, rollback and uninstall checks.
- No unproven strict-VM claims for macOS/Windows.

**Exit:** install tests and artifact digest verification pass.

### Phase 8 — Independent V&V (Days 18–20)
**Owners:** DeepSeek, GLM, Gemini, MiniMax  
**Budget:** verifier pools only

- DeepSeek: CLI/runner/real-KVM lifecycle tests.
- GLM: contract, error mapping, golden CLI behavior and package tests.
- Gemini: current dashboard route/browser/accessibility matrix.
- MiniMax: synthetic adversarial, privacy, tenant, sandbox and receipt tamper suite.

**Exit:** each verifier produces a concise evidence-backed report. No verifier patches product code.

### Phase 9 — Dashboard groundwork and bounded repair (Days 21–23)
**Owner:** Sonnet; Gemini verifies  
**Budget:** S5 remainder and S6, maximum $0.53 combined

- Sonnet implements only dashboard shell/flow changes backed by accepted APIs.
- Gemini reruns browser/accessibility suite on immutable SHA.
- Sonnet fixes only reproducible P0/P1 findings.
- No new pages for missing backend capabilities, no mock analytics and no marketing-site code.

**Exit:** repaired tests pass; unsupported features are explicitly NOT_IMPLEMENTED/BLOCKED.

### Phase 10 — Full regression and acceptance (Days 24–25)
**Owners:** all verifiers; human owner accepts  
**Budget:** no new development allowance beyond approved remainder

- Run required repository CI and the targeted regression matrix on final SHA.
- Confirm real KVM and offline receipt artifacts.
- Confirm no critical/high unresolved security/privacy findings.
- Reconcile all provider usage and stop at the global $6.75 model-charge ceiling, leaving $0.75 reserve.
- Human owner reviews known gaps and makes acceptance decision.

**Exit:** ACCEPTED or BLOCKED with explicit evidence. No date-driven waiver.

## 3. Critical dependency chain

Source audit and contract freeze  
→ native Go CLI and API client  
→ durable control-plane/runner contract  
→ Go runner integration  
→ real Firecracker/KVM guest execution  
→ evidence and independent teardown  
→ signed receipt and offline verification  
→ DeepSeek/GLM/MiniMax V&V  
→ bounded dashboard implementation and Gemini browser tests  
→ human acceptance.

## 4. Scope boundaries

Included in the $7.50 target:
- M1 native Go CLI and one deterministic command path;
- M1 control-plane and runner bridge;
- one authorized Linux x86_64 KVM runner;
- one pinned Python/pytest profile;
- signed receipt and independent offline verification;
- targeted dashboard architecture/browser groundwork.

Deferred:
- complete four-language release;
- all Core/Deep/Security features;
- hosted execution fleet;
- complete organization/team management;
- full dashboard navigation/features not supported by current APIs;
- autonomous merge/deploy, billing and marketplace.

## 5. Budget governance

The budget plan is the financial source of truth. Sonnet may not exceed $6.00; the four verifiers together may not exceed $0.75; $0.75 remains reserve. Every task has a pre-call reservation and post-call reconciliation. Stop rather than exceed.

## 6. Phase evidence checklist

At each exit, record:
- exact commit SHA and changed paths;
- owner and verifier;
- commands, exit codes and pass/fail/skip/not-run;
- real vs mocked environment;
- artifact identities/digests;
- unresolved findings and risk owner;
- budget consumed and remaining;
- rollback point;
- human decision where required.
