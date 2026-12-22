# WORKFLO: Pilot Product Requirements Document (PRD)

| Field | Value |
|---|---|
| Document | PRD v1.0 (Pilot) |
| Product | Workflo: execution trust infrastructure for software and autonomous agents |
| Pilot window | Day 1 = 2026-12-23; Days 1-14 build/test; Days 15-21 pilot ending 2027-01-12 |
| Team | Solo founder-engineer, 8 h/day |
| Budget | USD 100 AWS (model API excluded and separately capped) |
| Status legend | [E] established, [P] proposed, [?] unknown; verify in repo |
| Companion docs | TECH_STACK.md, DESIGN.md, AGENTS.md, CONTEXT.md |

> A requirement is done only when implementation status, test status, and its acceptance criterion are all satisfied.

## 1. Summary

Workflo runs untrusted code in a controlled, isolated environment, records behavior, verifies cleanup, and issues a cryptographically signed receipt independently verifiable by a third party.

The pilot serves 4-10 Security/DevSecOps and Platform design partners with hosted runner, CLI, GitHub Action, dashboard, and Receipt Inspector. Hero scenario: an agent boots a FastAPI or Express app inside the sandbox, probes it, and produces a signed receipt that a partner verifies independently.

## 2. Problem

CI says tests passed but cannot show constraints; sandboxes assert isolation without portable evidence; agents report completion without independent proof. Workflo addresses the gap: independently verify what executed, under what conditions, what evidence was collected, and whether cleanup completed.

## 3. Positioning

| Workflo IS | Workflo IS NOT |
|---|---|
| Trusted execution and verification infrastructure | Another AI coding tool |
| Producer of independently verifiable evidence | General CI/CD platform |
| Fail-closed | Generic sandbox-as-a-service |
| Deterministic verification; AI only explains | “AI testing product” |

Pilot target is Stage 2 (verifiable sandbox execution) with early Stage 3 (agent execution). Stages 4-5 are vision, not claims.

## 4. Personas

- **P1 Security/DevSecOps:** wants evidence untrusted code was contained; succeeds by running a hostile repo and independently verifying its receipt.
- **P2 Platform:** wants predictable pipeline integration and stable exit codes; succeeds by installing through npm, wiring the Action, and receiving a readable receipt.
- **P3 AI-agent team:** secondary, not a pilot recruiting target; wants least-privilege validation.

## 5. Goals and non-goals

Goals: full lifecycle on real partner repos (FastAPI/Express); live fail-closed and tamper demonstrations; at least 2 partner-independent receipt checks; at least 6 structured feedback sessions; measure reliability, cleanup, and cost/agent-minute.

Out of scope: cinematic 3D website (simple landing/docs instead); full GitHub App (GitHub Action instead); self-hosted tuned model/GPU; other frameworks; enterprise SSO/RBAC/billing/SOC 2; Windows/macOS; “production-grade,” “unbreakable,” or certification claims.

## 6. Key journeys

**J1 First run:** npm install, workflo init/doctor, authenticate, run a repo, watch stages, receive receipt and open dashboard. Acceptance: first receipt in <=15 minutes on clean Ubuntu 22.04/24.04 using docs alone.

**J2 Independent verification:** download receipt/evidence; verify offline with standalone verifier or web Inspector; tamper and see a specific failure. Acceptance: offline verification; tampering detected and named.

**J3 CI:** GitHub Action triggers run and reports exit code/link. Acceptance: stable exit codes; Action fails when run is not verified.

**J4 Hostile run:** malicious fixture (fork bomb, outbound network, host read) is contained or aborted. Acceptance: receipt never implies unverified success or cleanup.

## 7. Functional requirements

Priority P0 must ship; P1 should ship; P2 cut first. “Reuse” means verify/harden/test existing capability, not rebuild.

### 7.1 CLI and lifecycle

| ID | Req | Pri | Acceptance |
|---|---|---|---|
| FR-001 | init generates Node/Python config without source mutation (Vitest/Jest/Pytest) | P0 | Existing tests green; verified on two sample repos |
| FR-002 | doctor reports Landlock ABI, cgroup v2, nftables, namespaces, kernel | P0 | EC2 output matches STATUS baseline |
| FR-003 | security-gate nonzero on blocking findings | P0 | Blocking fixture returns documented code |
| FR-004 | 12-stage run contract | P0 | Each stage has inputs, outputs, failures, stable code |
| FR-005 | Stable exit codes and failure_stage/status for each failure | P0 | Inject each stage failure; code and receipt fields match |
| FR-006 | No stage after failed prerequisite | P0 | Injected ISOLATION failure never executes target |

### 7.2 Security enforcement

| ID | Req | Pri | Acceptance |
|---|---|---|---|
| SEC-001 | Network default-deny, explicit routes only | P0 | Sandbox egress fails at packet level |
| SEC-002 | Filesystem rootfs only | P0 | Host read/write fixtures fail |
| SEC-003 | Explicit Landlock ABI mismatch handling | P0 | Abort or explicitly record reduced enforcement |
| SEC-004 | Correct per-run nftables scope | P0 | Rules scoped and removed; other traffic unaffected |
| SEC-005 | cgroup attach fails closed | P0 | Injected attach failure aborts pre-execution |
| SEC-006 | CPU/memory/PID/wall time limits | P0 | Fork bomb, memory hog, infinite loop contained |
| SEC-007 | Kill full tree and verify processes/mounts/netns/cgroups/nft/temp residue | P0 | Zero residue or explicit cleanup-unverified; injected failure flagged |
| SEC-008 | 15+ automated adversarial cases | P0 | All contained or fail closed; results saved |

### 7.3 Evidence and receipts

| ID | Req | Pri | Acceptance |
|---|---|---|---|
| EV-001 | SHA-256 evidence ledger for logs/results/artifacts/events/metadata | P0 | Manifest covers all artifacts |
| EV-002 | Evidence failure marks incomplete | P0 | Receipt/report show incomplete |
| EV-003 | Ed25519 receipt v3 | P0 | Verifier accepts valid receipt |
| EV-004 | Receipt records actual enforcement | P0 | Fields reflect verified facts |
| EV-005 | Missing signing key means no trusted receipt | P0 | Explicit unsigned/untrusted outcome |
| EV-006 | Signed AgentActivity record | P0 | Record hash in manifest |

### 7.4 Verification

| ID | Req | Pri | Acceptance |
|---|---|---|---|
| VR-001 | Separate integrity, authenticity, execution validity | P0 | Failed isolation can be authentic/intact but invalid |
| VR-002 | inspect read-only; no sandbox/agent/model/mutation | P0 | Tests show no spawn/network/write |
| VR-003 | explain is interpretation, never pass/fail | P1 | Verdict identical with explain disabled |
| VR-004 | Tamper corpus: receipt/evidence/key/missing/malformed | P0 | Each rejected or specifically flagged |

### 7.5 Agent Runtime (Cortex)

| ID | Req | Pri | Acceptance |
|---|---|---|---|
| AG-001 | Boot/probe FastAPI or Express; health/endpoints/logs | P0 | Four healthy/buggy sample apps |
| AG-002 | Per-run tool allowlist; deny/log violations | P0 | Forbidden call denied and in AgentActivity |
| AG-003 | Every action recorded | P0 | Activity count equals tool log count |
| AG-004 | No egress except Gateway path | P0 | Packet capture shows no other egress |
| AG-005 | Enforce step/token/time budgets | P0 | Explicit budget_exceeded status |
| AG-006 | Agent findings advisory | P0 | Removing summary leaves verdict unchanged |

### 7.6 Privacy Gateway

| ID | Req | Pri | Acceptance |
|---|---|---|---|
| PG-001 | Source never reaches hosted model | P0 | Repo canaries absent from captured outbound payloads |
| PG-002 | Allowlisted context only | P0 | Builder rejects unknown context |
| PG-003 | Per-run short-lived inference token | P0 | Expired/other-run token rejected |
| PG-004 | Hash/log outbound request/response | P1 | Hashes present in manifest |

### 7.7 Hosted platform

| ID | Req | Pri | Acceptance |
|---|---|---|---|
| HP-001 | Managed OIDC for CLI/web | P0 | Unauthenticated requests rejected |
| HP-002 | Revocable scoped API tokens | P0 | Token scoped to user |
| HP-003 | Daemon queue, concurrency 2, job timeout | P0 | 20 sequential + 2 concurrent; no residue/orphans on restart |
| HP-004 | Per-user run/receipt/artifact isolation | P0 | Cross-user access denied by test |
| HP-005 | Per-user minute quotas | P0 | Exhaustion stops new run clearly |
| HP-006 | Artifact retention expiry | P1 | Lifecycle expiry verified |
| HP-007 | Per-run compute/model cost metering | P0 | Cost/agent-minute report for all pilot runs |

### 7.8 Dashboard and Inspector

| ID | Req | Pri | Acceptance |
|---|---|---|---|
| UI-001 | Run history/detail timeline | P0 | Stage status shown |
| UI-002 | Offline client-side receipt verification | P0 | Works offline in browser |
| UI-003 | Four panels: structure/signature/evidence integrity/policy | P0 | Tampered panel/reason named |
| UI-004 | Incomplete/unverified visually distinct from pass | P0 | Never green pass |
| UI-005 | Agent activity and teardown views | P1 | Exactly reflect receipt |
| UI-006 | Visual polish | P2 | Cut first |

### 7.9 Distribution and docs

| ID | Req | Pri | Acceptance |
|---|---|---|---|
| DI-001 | npm install on Ubuntu 22.04/24.04 | P0 | Clean-machine test |
| DI-002 | GitHub Action wrapper | P1 | Partner repo; fail if unverified |
| DI-003 | Quickstart, CLI, lifecycle, security, receipt, limits docs | P0 | First receipt <=15 minutes |
| DI-004 | Honest Security Limitations page | P0 | Published before pilot |
| DI-005 | Simple landing page without 3D | P1 | Live URL |

## 8. Non-functional requirements

| ID | Target |
|---|---|
| NFR-001 | >=90% run success excluding user-caused failures |
| NFR-002 | 100% cleanup verified or explicitly flagged |
| NFR-003 | 100% adversarial cases contained/fail closed |
| NFR-004 | Measure startup overhead; baseline first |
| NFR-005 | Measure reproducibility on 10 repeat runs |
| NFR-006 | Measure cost/agent-minute against $0.05-$0.10 hypothesis |
| NFR-007 | AWS under $100; alerts at $50/$80 |
| NFR-008 | Never quarantine security tests to get green CI |

## 9. Claims policy

Public claims must match adversarial and teardown evidence on supported Linux environments. A valid signature establishes integrity and authenticity within the trust model; it does not prove isolation or meaningful tests. Use “tamper-evident”; do not claim secure, tamper-proof, unescapable, certified, or production-ready security. The pilot report lists defensible and not-yet-defensible claims.

## 10. Success metrics

| Metric | Target |
|---|---|
| Adversarial cases contained or failed closed | 100% |
| Independently verified partner receipts | At least 2 |
| Active pilot users | At least 4; stretch target 10 |
| Feedback sessions | At least 6 |
| Run success excluding user-caused failures | At least 90% |
| Cleanup verified or explicitly flagged | 100% |
| Severity-1 security incidents | 0 |
| Cost per agent minute | Measured and reported |

## 11. Scope cut order

1. Inspector polish (UI-006)
2. GitHub Action (DI-002)
3. Express profile
4. Dashboard agent views (UI-005)

Never cut security enforcement (SEC-*), evidence/receipts (EV-*), verification (VR-*), Privacy Gateway (PG-*), teardown verification, or the honest limitations page.

## 12. Constraints and dependencies

Solo founder-engineer with 8 h/day; USD 100 AWS; one EC2 instance stopped when idle; third-party model API separately hard-capped; existing Python runtime, CLI, evidence ledger, and receipt v3 are preserved; partner recruiting starts Day 3.

## 13. Risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Isolation/teardown fixes overrun | High | High | Gate 1; cut scope, not security |
| Phase 7B status unknown | Medium | Medium | Resolve Day 1 |
| Linux CI flaky | High | High | Root-cause; never quarantine security tests |
| Fewer than 4 partners | Medium | High | Outreach to 10+ candidates beginning Day 3 |
| API cost overrun | Medium | Medium | Hard cap and per-call cost logs |
| Weak pilot signing-key storage | Medium | High | Publish limitation; plan KMS/HSM post-pilot |
| Solo burnout | Medium | High | Light Day 19 and strict scope cuts |

## 14. Open questions (resolve on Day 1)

1. Exact current status of Phase 7B inspect/explain.
2. Which of the Phase 6 gaps remain open.
3. Current receipt v3 schema, canonicalization, and exit-code table.
4. Where the existing Agent Runtime decision loop runs and how it reaches the model.
5. Current signing-key storage approach.
6. Whether Cortex is the name of the agent layer.

## 15. Release gates

**Gate 1 (end of Day 7):** all adversarial cases contained or failed closed, zero teardown residue, and tamper tests pass. If it fails, Days 8-9 become fix days and website/Action work is cut.

**Gate 2 (Day 14):** security suite green; 50-run soak complete; residue clean; privacy canary passes; cost report produced; 4-10 partners confirmed; runbook and rollback plan written.

## 16. Pricing note

The $0.05-$0.10 per agent compute minute figure is an early hypothesis, not a decision. Pilot is free; its purpose is to measure real cost.

## 17. Glossary

- **Run contract:** the 12-stage lifecycle with defined inputs, outputs, failure conditions, and error codes.
- **Receipt:** signed execution record (v3).
- **Evidence ledger:** hashed, append-only record of logs, results, artifacts, events, and metadata.
- **Teardown verification:** independent check that no run resources survive.
- **Privacy Gateway:** the only path from the user environment to the hosted model; minimizes context.
- **Fail closed:** uncertainty in a security control stops execution and is reported.
- **Cortex:** Workflo’s agent orchestration layer; assumed name, see AGENTS.md.

