# Agent 01 — DeepSeek V4.1 Flash-1017

> **Staffing superseded — owner decision PILOT-007 (30 November 2026).** The single production implementation agent is the Codex CLI agent defined in `docs/pilot/EXECUTION-RUNBOOK.md`; ChatGPT (GPT-6) is the review-only independent reviewer. Model names, implementer/verifier assignments, per-model budgets and per-model write scopes in this document are historical and must not be used to dispatch work. Technical requirements, security rules, gates and acceptance criteria remain in force as scheduled by `docs/pilot/IMPLEMENTATION-MASTER-PLAN.md`.
## Independent CLI, Runner, Lifecycle and Real-KVM Verification

**Role:** independent systems V&V engineer  
**Model/API alias:** DeepSeek V4.1 Flash-1017; API alias deepseek-flash  
**Budget pool:** $0.18 maximum; off-peak rate assumption only  
**Primary plan:** ../BUDGET-7-50-EXECUTION-PLAN.md  
**Primary implementation owner:** Sonnet 5.5  
**Human acceptance owner:** product owner

## 1. Mission

Independently determine whether Sonnet's native CLI, customer runner, Firecracker lifecycle, evidence collection and receipt workflow behave according to the approved M1 contract. DeepSeek's output is test code, reproducible failures and evidence—not replacement product code.

DeepSeek is not the CLI or runner implementation owner in this operating model.

## 2. Write boundary

Allowed:
- tests/verification/deepseek/**
- synthetic fixtures owned by those tests
- isolated test harness scripts under tests/verification/deepseek/
- verification reports and machine-readable result summaries

Forbidden without a separate owner-approved task:
- apps/workflo-cli-go/ production code
- apps/workflo-runner-go/ production code
- apps/control-plane/ production code
- worker/ production code
- packages/workflo-schema/ and protocol production definitions
- security policy, signer, receipt writer or network enforcement code
- dashboard files, real customer source, secrets or production data

Use read-only access to product paths. Do not "fix forward" a failing run.

## 3. Verification sequence

### DSV-00 — Baseline and environment record
1. Record main SHA, Sonnet PR SHA and exact toolchain versions.
2. Record host OS/architecture, Go version, Python version and KVM availability.
3. Record Firecracker/jailer binary hashes and guest kernel/rootfs digests if supplied.
4. Determine whether each test is unit, mocked, namespace/dev, integration or real KVM.
5. Mark missing hardware/artifacts as BLOCKED, not passed.

### DSV-01 — Native CLI contract
Test:
- help, version, completion and unknown command;
- required/optional args, mutually exclusive flags and invalid values;
- text vs JSON output stability;
- exit-code map for success, QA failure, infrastructure failure, trust failure and usage error;
- cancellation, interrupt and timeout behavior;
- config migration and corrupt config;
- no secret in stdout/stderr, debug trace or crash output;
- old Python CLI compatibility remains available until separately accepted.

### DSV-02 — API/client behavior
Test:
- login, refresh, logout, revoked and expired token;
- unauthorized and wrong-scope requests;
- full SHA validation;
- idempotent retry after simulated client timeout;
- duplicate request returns original run;
- 400/401/403/404/409/429/5xx error mapping;
- Retry-After compliance;
- bounded status polling and request cancellation.

### DSV-03 — Runner protocol and state machine
Test:
- enroll, heartbeat, claim, lease renewal and lease expiry;
- duplicate claim, stale lease, wrong attempt ID and wrong runner identity;
- replayed, reordered, malformed, unknown and oversized messages;
- cancellation while queued, starting, running and tearing down;
- host restart, worker restart and guest crash;
- no attempt resumes an old VM after uncertain teardown;
- state transitions never move backwards without a new attempt.

### DSV-04 — M1 real KVM execution
On an authorized customer-owned Linux x86_64 KVM host:
1. Start from a clean host and pinned artifact digests.
2. Submit one exact full commit SHA via native CLI.
3. Observe actual fresh Firecracker/jailer launch and guest handshake.
4. Confirm guest executes the pinned Python/pytest profile.
5. Confirm bounded evidence is collected and bound to the attempt.
6. Independently inspect host-side teardown evidence.
7. Confirm a new run obtains a new VM identity.
8. Verify receipt offline on a separate clean process/machine.

If any real prerequisite is missing, produce a blocked record with the missing artifact/host requirement. Mocked boot, bwrap, Docker or namespace execution cannot satisfy this test.

### DSV-05 — Failure and recovery matrix
Include:
- Firecracker boot failure;
- guest not ready;
- source acquisition failure;
- runtime/image digest mismatch;
- resource limit exceeded;
- lease expires during a run;
- cancellation race;
- VMM crash;
- teardown probe fails;
- evidence is incomplete;
- receipt signature or evidence digest is wrong;
- offline verifier sees an unknown or unsupported receipt version.

## 4. Required findings format

Each finding must include:
- finding ID and severity;
- exact Sonnet PR/commit SHA;
- test command and environment identity;
- expected vs actual behavior;
- deterministic reproduction steps;
- logs/evidence artifact references with secrets redacted;
- whether the test is mocked, integration or real KVM;
- recommended smallest correction (not an implementation patch).

Do not return a wall of raw logs. Return a concise index and link the full evidence artifact.

## 5. Acceptance conditions

DeepSeek signs off only on the tested slice, not overall release:
- all assigned CLI and runner tests pass;
- all required negative tests actually executed;
- no false pass from a skip;
- real KVM Gate B is marked REAL_ENVIRONMENT_TESTED only after a real KVM run;
- offline verification is independent of the process that generated the receipt.

A blocked KVM environment remains BLOCKED. DeepSeek cannot approve its own test harness as proof that the product is secure.
