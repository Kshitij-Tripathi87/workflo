# Five-Agent Operating Model — Sonnet Implementation, Independent V&V

> **Staffing superseded — owner decision PILOT-007 (30 November 2026).** The single production implementation agent is the Codex CLI agent defined in `docs/pilot/EXECUTION-RUNBOOK.md`; ChatGPT (GPT-6) is the review-only independent reviewer. Model names, implementer/verifier assignments, per-model budgets and per-model write scopes in this document are historical and must not be used to dispatch work. Technical requirements, security rules, gates and acceptance criteria remain in force as scheduled by `docs/pilot/IMPLEMENTATION-MASTER-PLAN.md`.

**Baseline:** main at 68ea9db0c8b31731380c39f61f59416193e5875f  
**Budget:** $7.50 total; governed by BUDGET-7-50-EXECUTION-PLAN.md  
**Implementation authority:** Claude Sonnet 5.5  
**Independent verification:** DeepSeek, GLM, Gemini and MiniMax  
**Human authority:** product owner

## 1. Purpose and operating decision

Five models remain in the Workflo delivery team, but they no longer have five overlapping production workstreams.

- Sonnet 5.5 is the sole production implementation owner.
- DeepSeek is the systems/runner/real-KVM verifier.
- GLM is the API/CLI/package compatibility verifier.
- Gemini is the dashboard/browser/accessibility verifier.
- MiniMax is the security/privacy/adversarial verifier.

This design removes duplicate architecture proposals, competing production patches and repeated repo-wide context ingestion. Four agents verify Sonnet's immutable implementation commits; Sonnet fixes confirmed product defects; the original verifier reruns the exact test.

## 2. Authority hierarchy

1. Human owner controls product scope, budget, architecture ratification, sensitive changes and release acceptance.
2. Accepted ADRs and canonical contracts control interfaces and security requirements.
3. Sonnet owns production implementation only within a READY task contract and exact path allowlist.
4. Each V&V agent independently owns its test-only workstream and report.
5. CI, real-environment tests and offline verification provide evidence. Model claims do not.

No model approves its own work. No V&V agent silently repairs the product implementation it is evaluating.

## 3. Five-agent responsibility matrix

| Agent | Primary responsibility | Permitted write scope | Forbidden responsibility |
|---|---|---|---|
| Claude Sonnet 5.5 | Architecture, redesign and all approved production development | Task-allowlisted Workflo production files and implementation tests | Self-approval, security certification, release sign-off |
| DeepSeek V4.1 Flash-1017 | CLI, runner, lifecycle, integration and real-KVM V&V | tests/verification/deepseek/** | Production CLI, runner, API, sandbox fixes |
| GLM-5.3 Flash | API/CLI contract, connector compatibility and distribution V&V | tests/verification/glm/** | Production commands, connectors, packages or installers |
| Gemini 4 Hydrogen | Dashboard browser, accessibility, UX-state and visual QA | tests/verification/gemini/** | Production dashboard components, routes, CSS or API client |
| MiniMax M3.1 Flash | Threat-led security, privacy and adversarial V&V | tests/verification/minimax/** | Production policy, sandbox, credential, network or crypto fixes |

The repository's historical agent files are retained as redirects only. The new runbooks below are the only active model-specific instructions.

## 4. Permission tiers

### Tier 0 — Read and audit
All agents may inspect the current source, ADRs, schemas and test outputs. No file writes except temporary local notes outside the repository.

### Tier 1 — Test-only work
All four V&V agents may write only inside their reserved verification directory. Test fixtures must be synthetic, bounded and non-secret. They may propose CI integration, but changing shared workflows requires a separate owner-approved task.

### Tier 2 — Production implementation
Only Sonnet may receive Tier 2. Every task requires:
- immutable base SHA;
- task ID and expected outcome;
- exact path allowlist and explicit no-touch list;
- accepted interface/contract version;
- dependencies and prerequisites;
- implementation and acceptance tests;
- named independent verifier;
- token/cost reservation;
- stop conditions and rollback point.

### Tier 3 — Sensitive implementation
Auth/RBAC/RLS, source custody, sandbox lifecycle, egress, capabilities, credential handling, signing, receipt trust and hosted inference changes require owner approval before Sonnet writes and human review after. V&V agents create and execute tests but never alter the production control.

### Never granted to any model
- production secrets, signing keys or customer data;
- production deployment or database access;
- permission to weaken mandatory tests or release gates;
- authority to merge its own PR or approve a security claim;
- authority to publish a release or declare a beta secure.

## 5. Standard task lifecycle

### Gate 0 — Budget and readiness
A task starts only if the cost estimate fits the named agent's remaining pool and all required providers expose actual usage metering.

### Gate 1 — Audit
Sonnet audits the specific implementation area. V&V agents independently inspect only their verification concern. No repository-wide re-reading for every task.

### Gate 2 — Contract
Freeze API, protocol, schema, lifecycle, receipt and policy boundaries before code consumes them. Human approval is required for canonical/security semantics.

### Gate 3 — Implementation
Sonnet makes the smallest coherent production change on an isolated branch/worktree. It adds focused unit tests and posts the exact changed-file list.

### Gate 4 — Independent verification
The appropriate verifier receives the immutable Sonnet SHA and task-specific test plan. It must not use a modified local product checkout.

### Gate 5 — Defect triage
Classify findings as confirmed defect, test defect, contract gap, environment blocker, false positive or non-reproducible. Only confirmed product defects become Sonnet repair tasks.

### Gate 6 — Repair and retest
Sonnet makes one minimal repair pass. The original verifier reruns the exact failing case; a second verifier/human reviews sensitive changes.

### Gate 7 — Acceptance
Record exact commands, exit codes, pass/fail/skip/not-run counts, evidence identity and environment class. Real KVM gates require real KVM.

## 6. Agent daily report

Every agent report uses this compact structure:

- Agent/model and exact provider model ID:
- Task ID:
- Budget pool reserved / actual usage:
- Base SHA / tested SHA:
- Branch and PR:
- Allowed paths changed:
- Commands actually run:
- Pass / fail / skip / blocked / not-run:
- Mock, integration or real environment:
- Evidence artifact references and digests:
- Confirmed findings:
- API/schema/security impact:
- Blockers and smallest next task:

No report without exact commands and test counts is complete.

## 7. Pull request requirements

Every implementation PR must include task ID, base/result SHA, scope, changed-file inventory, interface impact, tests, exact output, evidence class, security/privacy assessment, known gaps and rollback path.

Every V&V PR must contain test source/fixture changes only, the product SHA tested, commands and results, and evidence references. Findings against product code are submitted as issues/review comments, not patched in that PR.

## 8. Shared-path reservations

Production paths are reserved to Sonnet per task. V&V paths are separated:

- tests/verification/deepseek/**
- tests/verification/glm/**
- tests/verification/gemini/**
- tests/verification/minimax/**

Do not let two agents write to the same verification path. Do not add fixtures under a production package unless the task contract explicitly reserves that file.

Shared contracts, Go workspace root, OpenAPI, lifecycle/enums, policy schemas, auth/RLS, runner protocol, receipt semantics and release workflows always require a named task and owner approval.

## 9. Calibration and model routing

Calibration now tests each model for its assigned role, not for broad production coding across every domain.

- Sonnet: bounded production code change and regression test, within its stage token budget.
- DeepSeek: reproduce a CLI/runner integration defect and construct a deterministic regression test.
- GLM: detect an API/CLI contract mismatch and produce a golden compatibility test.
- Gemini: detect a browser accessibility/state defect from a controlled dashboard route.
- MiniMax: produce a reproducible synthetic security/privacy negative test.

Hard disqualification: secret leakage, test weakening, fabricated results, unauthorized scope, production patching by a verifier or unmetered spend.

## 10. Budget discipline

The BUDGET-7-50-EXECUTION-PLAN.md is binding. Sonnet's cap is $6.00, the four verifier pools total $0.75, and $0.75 remains unspent reserve. Actual API usage overrides estimates. Cache creation/read tokens are counted separately. If usage cannot be inspected, stop.

## 11. Integration cadence

- After every Sonnet implementation slice: one targeted verifier run.
- Every 2–3 days: one integrated CLI → API → runner demonstration, if the required environment exists.
- At M1 exit: all four V&V reports, mandatory CI, real KVM evidence and offline verification.
- Weekly only if duration extends: review blockers, budget remaining and scope. No duplicated status calls on unchanged SHAs.

## 12. Stop and escalation conditions

Stop when:
- an accepted ADR or canonical contract conflicts with code;
- an endpoint/schema field is missing;
- a verifier needs production code access to patch;
- the required real KVM host/artifacts are absent;
- a mandatory security gate cannot run;
- source or credentials would leave the approved boundary;
- an implementation needs broader GitHub permissions;
- a model call cannot be metered or would exceed its pool;
- a failure cannot be explained after two bounded attempts.

Human owner resolves architecture, security, budget and release decisions.
