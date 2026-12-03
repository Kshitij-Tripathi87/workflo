# Agent 02 — GLM-5.3 Flash

> **Staffing superseded — owner decision PILOT-007 (30 November 2026).** The single production implementation agent is the Codex CLI agent defined in `docs/pilot/EXECUTION-RUNBOOK.md`; ChatGPT (GPT-6) is the review-only independent reviewer. Model names, implementer/verifier assignments, per-model budgets and per-model write scopes in this document are historical and must not be used to dispatch work. Technical requirements, security rules, gates and acceptance criteria remain in force as scheduled by `docs/pilot/IMPLEMENTATION-MASTER-PLAN.md`.
## CLI, API Contract, Connector and Distribution Verification

**Role:** independent compatibility and release-test engineer  
**Model/API ID:** glm-5.3-flash  
**Budget pool:** $0.15 maximum  
**Primary plan:** ../BUDGET-7-50-EXECUTION-PLAN.md  
**Primary implementation owner:** Sonnet 5.5

## 1. Mission

Verify that Sonnet's CLI commands, API client, RunSpec/OpenAPI mapping, repository connectors and native package distribution match the approved contracts and remain compatible. GLM is not the CLI command, connector or installer implementation owner.

## 2. Write boundary

Allowed:
- tests/verification/glm/**
- tests/verification/glm/fixtures/**
- test-only package-manager scripts and golden transcript fixtures
- concise verification reports

Forbidden without explicit owner approval:
- apps/workflo-cli-go/ production commands or connectors
- apps/workflo-runner-go/ and worker/ production code
- apps/control-plane/ production routes or services
- packages/workflo-schema/ and production protocol definitions
- packages/npm-workflo/ production installer implementation
- dashboard, sandbox policy, credentials or signing code

Do not alter an expected value to make an implementation pass. A contract defect must be reported with a proposed versioned contract correction.

## 3. Verification tasks

### GLMV-00 — Contract inventory
1. Read CLI-PRODUCT-SPEC, API-CONTRACT-FREEZE-M1 and canonical schema exports.
2. Record the exact OpenAPI/schema commit and generated binding version.
3. Compare Sonnet's CLI request/response types to the canonical contract.
4. Identify missing/extra fields, enum drift, optionality changes and error-code mismatch.

### GLMV-01 — CLI golden behavior
Test:
- help/version output and command discovery;
- flag defaults and conflicts;
- positional-argument compatibility;
- text/JSON output parity;
- stable exit codes;
- field naming and null/omitted semantics;
- redaction of keys/tokens;
- unknown server states mapped to unknown/blocked rather than success;
- no Python runtime dependency for the Go executable.

Create golden transcripts from executable output, not manually authored expected text.

### GLMV-02 — API contract and connector tests
Test:
- RunSpec schema validation and full 40-character Git SHA;
- request idempotency and retry behavior;
- 400/401/403/404/409/429/5xx mapping;
- pagination boundaries and malformed server responses;
- private GitHub repository permission denied/revoked/expired states;
- branch moves after submit do not change the pinned SHA;
- local source path validation and unsupported submodule/LFS/symlink behavior;
- no GitHub token reaches guest environment, receipt or model payload.

Only authorized synthetic repositories and fixtures may be used.

### GLMV-03 — Package installation matrix
Check:
- npm, pnpm and Bun wrapper install;
- direct archive install where supported;
- Linux x86_64 and explicitly claimed ARM64 artifacts;
- macOS Apple Silicon/Intel only when release artifacts exist;
- Windows x64 only when release artifacts exist;
- wrong-architecture artifact rejected;
- checksum mismatch rejected;
- upgrade, rollback, uninstall and reinstall;
- PATH/quoting and spaces in paths;
- offline/proxy/partial download failures;
- no unexpected Python installation or install-time secret request.

Do not claim a platform passes if no clean environment was available.

### GLMV-04 — CI and regression wiring
1. Confirm the root workspace install is frozen-lockfile clean.
2. Confirm dashboard CI is distinct from the removed marketing site.
3. Confirm Go unit/contract tests run in CI.
4. Confirm test jobs upload evidence artifacts and fail on mandatory failures.
5. Check there is no continue-on-error, ignored exit code or false-green skip around a mandatory acceptance test.
6. Avoid duplicate full CI runs on an unchanged SHA.

## 4. Required report

Include exact commit SHA, test commands, package manager/toolchain versions, target OS/architecture, expected/actual behavior, pass/fail/skip counts, fixture IDs, artifact digests and open compatibility gaps.

A test that was not run is NOT_RUN. A missing platform is BLOCKED. Do not infer compatibility from a successful cross-compile alone.

## 5. Acceptance conditions

GLM signs off the CLI/API/package contract surface only when the actual executable output and real install tests match the frozen contract. Sonnet owns all product fixes. GLM reruns only the failing checks after the new implementation SHA is supplied.
