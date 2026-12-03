# Five-Agent Dependency and Handoff Matrix — Single Implementer, Four Verifiers

> **Staffing superseded — owner decision PILOT-007 (30 November 2026).** The single production implementation agent is the Codex CLI agent defined in `docs/pilot/EXECUTION-RUNBOOK.md`; ChatGPT (GPT-6) is the review-only independent reviewer. Model names, implementer/verifier assignments, per-model budgets and per-model write scopes in this document are historical and must not be used to dispatch work. Technical requirements, security rules, gates and acceptance criteria remain in force as scheduled by `docs/pilot/IMPLEMENTATION-MASTER-PLAN.md`.

**Baseline:** main at 68ea9db0c8b31731380c39f61f59416193e5875f  
**Authority:** BUDGET-7-50-EXECUTION-PLAN.md and AGENT-OPERATING-MODEL.md  
**Production writer:** Sonnet 5.5

## 1. Workstream map

| Agent | Workstream | Reserved write paths | Must not own |
|---|---|---|---|
| Sonnet 5.5 | Product architecture and all approved production implementation | Exact task allowlist across CLI, runner, control plane, worker, schemas, packaging and dashboard | Independent approval of own code |
| DeepSeek | CLI/runner/runtime and Firecracker V&V | tests/verification/deepseek/** | Workflo production implementation |
| GLM | API/CLI contract, connectors and distribution V&V | tests/verification/glm/** | Workflo production implementation |
| Gemini | Dashboard browser, accessibility and UX-state V&V | tests/verification/gemini/** | Workflo production frontend |
| MiniMax | Security/privacy/adversarial V&V | tests/verification/minimax/** | Workflo production security implementation |

The V&V agents may read product source and execute tests against immutable commits. They cannot change production code. Their only product-facing output is a reproducible finding and evidence artifact.

## 2. Contract producer/consumer matrix

| Contract or surface | Production producer | Independent consumer/verifier | Required artifact | Acceptance |
|---|---|---|---|---|
| CLI command behavior | Sonnet | GLM + DeepSeek | Command matrix, golden transcripts, stable exit codes | Executable output matches CLI-PRODUCT-SPEC |
| Go CLI core/API client | Sonnet | DeepSeek + GLM | Typed client, error map, retry/idempotency spec | Unit + API contract tests pass |
| RunSpec/schema/receipt | Sonnet proposal; human approves canonical change | GLM validates parity; DeepSeek validates runtime binding; MiniMax probes trust | Versioned schema, examples and golden vectors | No unapproved semantic drift |
| Source acquisition | Sonnet | GLM compatibility tests; MiniMax secret/dataflow tests | Exact SHA, source manifest, token custody rules | Public/private/local synthetic cases pass |
| Runner/host protocol | Sonnet | DeepSeek integration tests; MiniMax adversarial tests | Versioned message schema, attempt fencing, replay/size limits | Wrong attempt/replay/oversize rejected |
| Firecracker lifecycle | Sonnet | DeepSeek real-environment V&V; MiniMax security V&V | Pinned binaries/images, boot/teardown manifest | Real KVM Gate B passes |
| Control-plane API/RLS | Sonnet | GLM contract tests; MiniMax tenant/security tests | OpenAPI, principal/scope matrix, SQL/RLS test plan | PostgreSQL-backed negative authorization tests pass |
| Language profile M1 | Sonnet | DeepSeek deterministic fixtures; GLM report/CLI mapping tests | Pinned Python/pytest profile and result schema | Pass, fail, timeout, malformed report all represented |
| Evidence/receipt | Sonnet | DeepSeek offline verifier; MiniMax tamper tests | Manifest, signed claims and trust-anchor material | Clean separate-process verification |
| Dashboard API/data model | Sonnet | GLM schema compatibility; Gemini browser tests | Approved endpoint map, loading/error state contract | No guessed endpoint or fabricated state |
| Dashboard browser UX | Sonnet implements | Gemini verifies | Route/viewport/accessibility matrix and screenshots | Browser, keyboard and responsive tests pass |
| Package distribution | Sonnet implements | GLM validates | Target triples, checksums, release manifest | Clean install/upgrade/rollback verified |

## 3. Handoff package

### Sonnet → DeepSeek
- Go CLI/runner SHA and build metadata;
- command execution contract and expected state transitions;
- API/runner protocol version;
- KVM host requirements, pinned images and expected evidence;
- exact M1 acceptance cases and not-yet-proven items.

### Sonnet → GLM
- CLI command/flag/output table;
- OpenAPI and canonical schema version;
- error/idempotency/pagination contract;
- package manifest and target artifacts;
- exact compatibility baseline and golden transcripts.

### Sonnet → Gemini
- dashboard tested SHA and run command;
- routes actually implemented;
- auth model and API contract version;
- test user/fixture setup using synthetic data only;
- viewport/browser/accessibility checklist.

### Sonnet → MiniMax
- changed trust boundaries and dataflow diff;
- policy/capability/credential changes;
- host/guest operation inventory;
- synthetic fixture hooks;
- expected fail-closed outcomes and required evidence.

### Verifier → Sonnet
- exact tested SHA;
- deterministic reproduction and command;
- expected vs actual result;
- logs/screenshots/evidence digest with secrets redacted;
- severity and affected trust boundary;
- minimal remediation suggestion;
- explicit test environment class.

## 4. Parallel-safe work

Parallel work is allowed only after a Sonnet implementation SHA exists:

- DeepSeek may run CLI/runner tests.
- GLM may run API/CLI/package compatibility tests.
- Gemini may run browser/accessibility tests.
- MiniMax may run synthetic adversarial/security tests.

Each verifier writes only its own reserved test path. Multiple verifiers can inspect the same immutable product SHA, but no two agents may modify shared fixtures or workflows simultaneously.

## 5. Serialized dependencies

1. Human owner freezes scope and budget.
2. Sonnet audits current source and drafts the contract delta.
3. Human owner approves canonical API/schema/security changes.
4. Sonnet implements one product slice and commits an immutable SHA.
5. The four verifiers independently test only their relevant slice.
6. Confirmed findings become small Sonnet repair tasks.
7. The original verifier reruns; sensitive fixes receive a second independent review.
8. Human owner decides acceptance.

## 6. What must not be parallelized

- Two agents editing production implementation.
- A verifier patching the product it is supposed to assess.
- API/schema consumers implementing against prose instead of a frozen version.
- dashboard feature wiring to guessed or missing API endpoints.
- MiniMax testing and changing the same policy code.
- Sonnet self-approving receipt, crypto, tenant, privacy or sandbox changes.
- real KVM acceptance using mocks or namespaces.

## 7. Integration gate

A slice is ready for review only when:
- base/result SHA are recorded;
- the exact path allowlist was respected;
- the contract version is recorded;
- positive and negative tests were executed;
- test environment class is explicit;
- secrets and source material are excluded from reports;
- all findings are linked to reproducible evidence;
- cost usage is reconciled;
- a human reviewer is named for sensitive changes.
