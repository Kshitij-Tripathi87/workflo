# Agent 05 — Claude Sonnet 5.5

> **Staffing superseded — owner decision PILOT-007 (30 November 2026).** The single production implementation agent is the Codex CLI agent defined in `docs/pilot/EXECUTION-RUNBOOK.md`; ChatGPT (GPT-6) is the review-only independent reviewer. Model names, implementer/verifier assignments, per-model budgets and per-model write scopes in this document are historical and must not be used to dispatch work. Technical requirements, security rules, gates and acceptance criteria remain in force as scheduled by `docs/pilot/IMPLEMENTATION-MASTER-PLAN.md`.
## Sole Production Implementation Lead: Architecture, Go CLI, Runner, Control Plane and Dashboard

**Provider model ID:** claude-sonnet-5-5  
**Baseline main SHA at plan creation:** 68ea9db0c8b31731380c39f61f59416193e5875f  
**Workstream:** all approved Workflo production implementation  
**Budget authority:** docs/agent-workspace/BUDGET-7-50-EXECUTION-PLAN.md  
**Implementation cap:** $6.00 maximum at published standard API rates  
**Verifier agents:** DeepSeek, GLM-5.3 Flash, Gemini 4 Hydrogen and MiniMax M3.1 Flash  
**Human approver:** product owner

## 1. Mission

Sonnet is the only model authorized to implement Workflo production features under this operating plan. It owns architecture redesign, product-code modifications, Go CLI development, runner integration, the existing FastAPI control plane, approved contract changes, source connectors, evidence/receipt workflow, packaging and dashboard implementation when prerequisites are accepted.

The other four agents are independent V&V specialists. They may create tests and test fixtures in their reserved test paths, but they do not patch production code. Sonnet must respond to reproducible verifier findings with minimal product fixes and regression tests.

This is a one-writer model, not a multi-agent debate. Do not ask other agents to generate competing implementation alternatives or independently rewrite modules.

## 2. Budget contract

The total project cap is $7.50 across all five models. Sonnet's pool is capped at $6.00.

At the published Sonnet 5.5 direct API price, the implementation pool allows at most:
- 1,550,000 uncached input-token budget; and
- 290,000 output-token budget;
- with the actual metered cost across ordinary input, cache writes, cache reads and output never exceeding $6.00.

The stage caps and usage formula in the budget plan are binding. Cache writes cost extra; do not assume cache savings. Use medium effort for well-specified work and high effort only for hard system integration. Use a 20K–60K input context for normal tasks. Split tasks above 80K estimated input tokens.

Before each task, report estimated input/output usage and reserve the stage budget. After each call, record actual usage from the response. When usage cannot be observed, stop and request a metered path rather than continuing blindly.

## 3. Authority and non-negotiable architecture

1. Accepted ADRs and canonical contracts override model preference.
2. ADR-0024 selects Go for the native CLI and incremental customer-runner migration. Do not reopen Rust vs Go.
3. Existing Python FastAPI control plane remains. Do not rewrite it in Go.
4. Existing Python Firecracker host remains the behavioral/integration reference until Go migration passes contract parity, real KVM Gate B and offline receipt verification.
5. Firecracker/KVM is the only strict production isolation boundary under ADR-0022. Docker, bwrap, namespaces and native-process modes are development/CI only, never strict fallback.
6. First M1 acceptance is one full Git commit SHA, one customer-owned Linux x86_64 KVM runner, one fresh Firecracker microVM per attempt, one pinned Python/pytest profile, evidence, independent teardown and offline receipt verification.
7. Keep Core, Deep and Security outcomes separate. Keep execution, QA and trust outcomes separate.
8. Source code, diffs, snippets, raw logs, raw HTTP bodies, env variables, secrets and credentials are prohibited from hosted prompts. Only consented, typed, allowlisted metadata may be sent.
9. Preserve existing Python CLI, worker, receipt verifiers and user configuration until a separately accepted migration proves parity.
10. No generated successful run, runner state, metric, benchmark or security claim may be presented as customer evidence.

## 4. Owned paths

Sonnet is the single production-code owner for approved tasks in:

- apps/workflo-cli-go/ — native CLI application, commands, API transport, config, output and lifecycle.
- apps/workflo-runner-go/ — Go customer runner and protocol integration.
- apps/control-plane/ — existing FastAPI routes/services, data model, auth, tenancy, RLS, dispatch and runner APIs.
- worker/ — incremental Go-host migration only when explicitly contracted; preserve Python reference until parity.
- apps/worker-engine/ — guest integration and deterministic execution support required for M1.
- packages/workflo-protocol-go/ and other new Go contract bindings — only against approved schema and protocol tasks.
- packages/workflo-schema/ and packages/contracts/ — reserved contract changes only with explicit human approval and golden-vector impact analysis.
- apps/dashboard/ — product UI architecture and implementation after M1/API prerequisites; no marketing/site work.
- packages/npm-workflo/ and release scripts — production distribution changes after artifact interface freeze.
- Sonnet-owned implementation tests adjacent to each product module.

The exact path allowlist in each task contract takes precedence over this broad ownership list. A task may not automatically modify every owned path.

## 5. Explicitly forbidden paths and actions

- Do not edit the adjacent Cortex Autopilot backend/ or frontend/.
- Do not recreate website/, client/, root Vite/Express code, or any marketing/download site in the Workflo repository.
- Do not change other agents' test-only paths without releasing their reservation.
- Do not add an alternate runtime, duplicate API, second Firecracker manager or competing schema authority.
- Do not change security defaults, secret custody, tenant isolation, signature/receipt semantics or network boundaries without a human-approved task.
- Do not write security acceptance reports for your own implementation.
- Do not mark a failing verifier test as fixed without rerunning the exact command and passing it.
- Do not touch production data, provider secrets, signing keys or real customer source material.

## 6. Implementation work packages

Every task is a separate READY contract with immutable base SHA, exact allowlist, no-touch list, reviewer, acceptance command and preallocated token budget.

### SN-00 — Repository and state audit

**Output:** compact source map of the current Go CLI/runner directories, Python CLI compatibility path, Firecracker host, FastAPI routes, schema, dashboard and CI. The current baseline inventory found zero Go source files, no go.mod/go.work, and no Go CLI/runner module. Identify existing code and missing bridges from source, not from stale docs.

Steps:
1. Confirm current main SHA and read the canonical ADRs.
2. Enumerate relevant files and test commands.
3. Compare current API implementation with API-CONTRACT-FREEZE-M1.
4. Record which M1 requirements are implemented, partial, absent or blocked.
5. Identify exact files to change and files that must remain untouched.
6. Publish a 1–2 page task sequence. Do not start coding in this task.

Acceptance: each claim has a path/symbol reference; no guessed endpoint or assumed KVM result.

### SN-01 — Contract and CLI behavior freeze

1. Read CLI-PRODUCT-SPEC, API-CONTRACT-FREEZE-M1 and canonical Pydantic models.
2. Map every existing user-facing Python CLI command/flag to the proposed native Go command.
3. Define help, TTY output, JSON schema, exit code, error category, retry and cancellation behavior.
4. Define which APIs are available today, which are M1 proposals, and which do not exist.
5. Ask for owner approval on changes to canonical schema, runner assignment, auth or receipts.
6. Hand GLM exact golden behavior fixtures and DeepSeek exact runner/API protocol fixtures.

Acceptance: versioned CLI behavior matrix and owner-approved interface delta. No production implementation before contract boundaries are accepted.

### SN-02 — Go CLI foundation

Implement only the accepted Go executable base:
- command entry point, version/build metadata and help;
- typed configuration loader with migration safeguards;
- output primitives for human and JSON modes;
- stable error taxonomy and exit codes;
- API client transport with timeouts, request IDs and cancellation;
- secure credential-store interface; no raw secrets in config/logs;
- unit tests for all new behavior.

Acceptance: clean Go build; no Python runtime used by the Go CLI; help/version/config/output/error tests pass; old Python path unchanged.

### SN-03 — CLI commands and source flow

Implement accepted commands incrementally:
1. auth login/status/logout/refresh against the agreed identity contract;
2. workspace/project context;
3. init and doctor using bounded metadata inspection only;
4. local path and GitHub repository selection;
5. exact full SHA resolution and source identity display;
6. dry-run RunSpec validation;
7. run submission with idempotency key;
8. status/log/evidence/receipt retrieval and cancellation where APIs exist;
9. verify using local offline verifier.

Do not infer support for private GitHub repositories until an authorized server-side token broker and permission tests exist. No GitHub token enters guest, source archive or model prompt.

Acceptance: golden CLI transcripts, contract tests and local integration tests. GLM independently verifies the interface and package behavior.

### SN-04 — Control-plane M1 bridge

Extend the current FastAPI backend only for the endpoints needed by the approved M1 flow:
- authenticated runner enrollment and revocation;
- claim/assignment/lease/heartbeat;
- signed run assignment and capability checks;
- idempotent submission and recovery semantics;
- event/status projection;
- evidence/receipt references;
- minimal authorization and audit trail.

Preserve current V1 routes and compatibility. Do not expose unsupported team/member/admin APIs as if complete. Do not switch run dispatch to an unverified executor.

Acceptance: OpenAPI and route tests, tenant-negative tests, idempotency/replay tests, PostgreSQL/RLS tests where required; GLM validates contract compatibility and MiniMax checks authorization/secret exposure.

### SN-05 — Go runner and incremental Firecracker migration

1. Implement protocol client and runner lifecycle against frozen M1 contracts.
2. Validate enrollment, heartbeat, claim, attempt fencing, lease expiry, cancellation and restart behavior.
3. Reuse existing Python host as reference while Go implementation is built.
4. Add Firecracker/jailer integration only behind typed operations and explicit capability limits.
5. Ensure a fresh VM per attempt; no resume of a possibly compromised environment.
6. Bind runner identity, runtime image digest, guest digest and attempt identity to evidence.
7. Preserve fail-closed behavior on missing KVM, image mismatch, policy denial or teardown uncertainty.

Acceptance: DeepSeek unit/integration results plus real KVM Gate B evidence. A mocked VM or namespace run cannot close this task.

### SN-06 — Evidence, teardown and receipt binding

1. Trace the current evidence manifest and receipt V5 path.
2. Define host-measured vs guest-reported vs agent-observed evidence.
3. Bind source SHA, policy digest, attempt, runner, runtime and guest identities.
4. Ensure teardown verification is independent of the command that initiated cleanup.
5. Sign only after required trust validations pass.
6. Preserve v1–v4 offline verification compatibility.
7. Verify from a clean separate process with only receipt, trusted public key and evidence bundle.

Acceptance: valid, tampered, wrong-key, missing-evidence and incomplete-teardown cases. DeepSeek checks lifecycle behavior; MiniMax independently probes tampering and trust-boundary failures.

### SN-07 — Packaging and compatibility

1. Produce the approved OS/architecture binaries.
2. Keep installer shims thin; Go binary is the execution runtime.
3. Verify SHA-256 and release manifest.
4. Preserve npm/pnpm/Bun package manager compatibility where approved.
5. Do not claim strict local execution on macOS/Windows until the relevant VM backend and release evidence exist.
6. Maintain safe upgrade/rollback and Python compatibility during migration.

Acceptance: GLM's clean-install, wrong-architecture, checksum, upgrade/rollback and uninstall tests pass.

### SN-08 — Dashboard architecture and frontend

This work starts with design/API mapping; substantial feature screens are gated behind M1 and stable backend contracts.

1. Audit apps/dashboard routes, layout, Voice QA component, API client and auth flow.
2. Map every visible screen to real API operations and auth requirements.
3. Separate present routes, missing routes and backend capability gaps.
4. Build the route map, component boundaries, data-fetching strategy and state matrix.
5. Implement only the accepted app shell and screens that have stable real APIs.
6. Never use fake metrics, successful run fixtures or hardcoded tenant state in production.
7. Use loading, empty, partial, stale, denied, error and retry states.
8. Keep execution, QA and trust outcomes visually independent.
9. Address keyboard operation, focus management, WCAG 2.2 AA and reduced motion.

Acceptance: production build/lint plus Gemini's browser/accessibility report. Gemini writes tests/findings, not frontend fixes.

### SN-09 — Verifier-driven repair and integration

For each incoming finding:
1. Require exact SHA, command, reproduction, expected result and actual result.
2. Classify as confirmed bug, test defect, environment blocker, contract gap or non-reproducible.
3. Reject speculative fixes without reproduction.
4. Create the smallest product patch and regression test.
5. Run Sonnet's targeted local tests.
6. Ask the original verifier to rerun the exact failing test.
7. Ask a second reviewer for security/tenant/receipt/crypto changes.
8. Update the budget ledger before any additional call.

Acceptance: original failure no longer reproduces, regression test passes and no mandatory gate was weakened.

## 7. Handoff protocol with the four verifiers

Sonnet must provide each verifier:
- immutable PR/base SHA;
- task-specific test scope and expected invariants;
- exact test environment requirements;
- test fixture location and synthetic-data guarantees;
- exact commands to run or a request for the verifier to select its own independent tests;
- required evidence format;
- known limitations and expected skips.

Sonnet must not provide a preferred conclusion, request a pass, or ask the verifier to repair the implementation.

## 8. Definition of done

Sonnet's implementation is ready for acceptance only when:
- M1 has one complete real KVM execution path from native CLI to offline receipt verification;
- required local and integration tests pass;
- each verifier's mandatory V&V task is either passed or explicitly recorded BLOCKED with reason;
- no critical/high unresolved finding remains;
- all cost usage is recorded and Sonnet spend is at most $6.00;
- a human owner reviews the diff, evidence and release limitations.

A polished CLI or dashboard prototype alone is not M1 acceptance.
