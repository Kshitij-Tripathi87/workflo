# Workflo Engineering Work-Package and Acceptance Templates
**Document ID:** WF-ENG-TEMPLATES-001  
**Version:** 1.0  
**Applies to:** WORKFLO-IMPLEMENTATION-PLAN-V2.md and WORKFLO-TEST-CASE-CATALOG-V1.md

---

## 1. Work-package contract template

Copy this template for every implementation task. Do not begin code changes until the source SHA, scope, tests and evidence path are filled.

### Task identity
- Task ID:
- Title:
- Parent phase:
- Product feature IDs:
- Non-functional requirement IDs:
- Priority: P0 / P1 / P2 / P3
- Implementer:
- Independent reviewer:
- Acceptance owner:
- Created date:
- Target evidence class:

### Baseline
- Repository:
- Base branch:
- Exact base SHA:
- Current PR dependency:
- Worktree path:
- Initial git status:
- Python / Go / Node / pnpm / PostgreSQL / Docker / KVM versions:
- Host OS and architecture:

### Scope
- Required behaviour:
- Existing behaviour:
- Defect or missing acceptance case:
- In-scope paths:
- Forbidden paths:
- Explicit non-goals:
- API / schema / DB / migration impact:
- Backward compatibility requirement:
- Security/privacy boundary:
- Data classification and retention impact:

### Design contract
- Proposed behaviour:
- State transitions and their authority:
- Inputs and validation:
- Outputs and canonical schema:
- Idempotency key and replay semantics:
- Permission checks:
- Budget and resource limits:
- Failure classification:
- Cancellation and recovery:
- Logging / audit / evidence:
- Rollback / compatibility:

### Dependencies and blockers
- Upstream PRs / commits:
- Required decisions / ADRs:
- Required secrets or credentials (names only; never values):
- Required external infrastructure:
- Required human/independent review:
- Blocked conditions:
- Work that can continue if blocked:

### Test contract
- Test IDs:
- Existing test files/functions:
- New test files/functions:
- Positive cases:
- Negative/security cases:
- Boundary cases:
- Concurrency cases:
- Failure-injection cases:
- Service integration cases:
- Platform tests:
- End-to-end journeys:
- Exact commands:
- Expected outcomes:
- Required evidence class:
- Mandatory tests that must not skip:

### Evidence
- Evidence directory:
- REPORT.md:
- environment.txt:
- versions.txt:
- commands.log:
- cases.jsonl:
- result XML/log files:
- artifact manifest:
- SHA256SUMS:
- Sanitization/secret-scan method:

### Exit criteria
- Functional:
- Contract:
- Authorization:
- Security/privacy:
- Reliability/recovery:
- Cross-client consistency:
- Test result totals:
- Evidence digest verification:
- Independent review:
- Remaining blockers:
- Final status:

### Stop conditions
Stop and document rather than weaken the requirement when:
- an accepted ADR or canonical contract would be violated;
- a secret, customer source or credential store might be exposed;
- a strict runtime would silently fall back;
- a mandatory test cannot run in the required evidence class;
- a DB migration cannot be safely rolled back or forward-recovered;
- the proposed change expands privilege or adds arbitrary execution;
- two bounded attempts fail without a diagnosed cause.

## 2. Pull request description template

### Summary
Describe the exact product behaviour added or corrected.

### Baseline
- Base SHA:
- Head SHA:
- Related phase/task:
- Depends on PR(s):

### Requirements
List the F-xx and NFR-xx identifiers addressed.

### Scope
- Changed paths:
- Out-of-scope paths verified unchanged:
- API/schema/migration changes:
- Compatibility impact:

### Verification
For each command, list exact invocation, environment and result.
- Tests passed:
- Tests failed:
- Tests blocked:
- Tests not run:
- Tests skipped:
- Tests not applicable:
- Browser checkpoints:
- CI workflow run IDs:
- Real platform evidence, if any:
- Offline verifier result:

### Security and reliability
- Authorization and tenant tests:
- Negative/adversarial cases:
- Failure injection and recovery:
- Secrets/source scan:
- Resource/egress/teardown evidence:
- Independent reviewer disposition:

### Evidence
- Evidence path:
- SHA256SUMS verified:
- External artifact locations/digests:
- Known limitations:

### Release effect
State exactly which gate advances and which gates remain open. Do not state production-ready unless all production gates are ACCEPTED.

## 3. Per-test-case execution record template

One record per test case. Prefer JSONL or CSV so results can be queried and compared.

Required fields:
- test_case_id;
- test_case_version;
- product_feature_id;
- source_sha;
- branch;
- pull_request;
- test_file;
- test_function_or_command;
- test_layer;
- evidence_class;
- environment_id;
- operating_system;
- architecture;
- tool_versions;
- fixture_ids;
- fixture_digests;
- started_at;
- finished_at;
- duration_ms;
- status;
- expected;
- actual;
- exit_code;
- failure_reason;
- blocked_reason;
- skip_reason;
- artifact_refs;
- artifact_sha256;
- reviewer;
- reviewer_disposition.

Permitted status values:
- PASS
- FAIL
- BLOCKED
- NOT_RUN
- SKIPPED
- NOT_APPLICABLE

Do not include raw secrets, source code, access tokens, passwords or signing key material.

## 4. Task evidence report template

# TASK-ID — Evidence Report

## Summary
- Task:
- Source SHA:
- Branch / PR:
- Environment class:
- Status:
- Linked features and NFRs:

## Changed behaviour
Describe the behaviour and the code paths responsible.

## Test execution
| Test ID | Test file/function | Command | Environment | Result | Evidence |
|---|---|---|---|---|---|

## Counts
| Result | Count |
|---|---:|
| PASS | |
| FAIL | |
| BLOCKED | |
| NOT_RUN | |
| SKIPPED | |
| NOT_APPLICABLE | |

## First failures and repairs
Preserve first failing run, root cause, patch and rerun.

## Security and privacy
List relevant threat cases, access-control checks, redaction and review.

## Reliability
List restarts, cancellation, retry, lease, artifact and teardown exercises.

## Evidence integrity
- Artifact manifest:
- SHA256SUMS:
- Hash verification result:
- Offline verification result:
- Evidence limitations:

## Review
- Independent reviewer:
- Human/security reviewer:
- Findings:
- Disposition:

## Remaining work
List blocked or unimplemented requirements without hiding them.

## Final classification
Select one: MOCK_TESTED / LOCAL_INTEGRATION_TESTED / PLATFORM_INTEGRATION_TESTED / REAL_KVM_TESTED / OFFLINE_VERIFIED / ACCEPTED / BLOCKED.

