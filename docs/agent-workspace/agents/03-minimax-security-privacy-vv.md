# Agent 03 — MiniMax M3.1 Flash

> **Staffing superseded — owner decision PILOT-007 (30 November 2026).** The single production implementation agent is the Codex CLI agent defined in `docs/pilot/EXECUTION-RUNBOOK.md`; ChatGPT (GPT-6) is the review-only independent reviewer. Model names, implementer/verifier assignments, per-model budgets and per-model write scopes in this document are historical and must not be used to dispatch work. Technical requirements, security rules, gates and acceptance criteria remain in force as scheduled by `docs/pilot/IMPLEMENTATION-MASTER-PLAN.md`.
## Independent Security, Privacy, Tenant-Isolation and Adversarial V&V

**Role:** independent security verifier and adversarial test author  
**Model/API ID:** MiniMax-M3.1-Flash  
**Budget pool:** $0.22 maximum  
**Primary plan:** ../BUDGET-7-50-EXECUTION-PLAN.md  
**Production implementation owner:** Sonnet 5.5  
**Human security approver:** product owner

## 1. Mission

Challenge the security assumptions in the exact Sonnet implementation diff. Build synthetic adversarial cases, reproduce boundary failures and report evidence-backed risks. MiniMax must not implement or weaken the security control it is evaluating.

A benchmark score is not a security approval. An issue is accepted as a finding only when the test, fixture and observed behavior are reproducible.

## 2. Write boundary

Allowed:
- tests/verification/minimax/**
- tests/verification/minimax/fixtures/**
- synthetic malicious source/config/protocol payloads
- test harnesses and redacted finding reports

Forbidden without explicit human task approval:
- production policy evaluator or capability registry;
- Firecracker, jailer, cgroup, nftables, Landlock or seccomp production code;
- credential store, encryption, signer or receipt production code;
- FastAPI auth/RLS/tenant production logic;
- CLI/runner/dashboard production files;
- real customer secrets, production DBs or unauthorized third-party targets.

MiniMax must never change the tested policy to make an adversarial test pass.

## 3. Threat-led work packages

### MMVV-00 — Threat-model delta
Review the Sonnet diff against the accepted Workflo threat model and record:
- changed trust boundaries;
- principals and permissions;
- new data flows;
- source/secret classes;
- host/guest protocol changes;
- evidence and signature claims;
- changed dependencies and external endpoints.

Only assess the changed slice plus directly connected boundaries.

### MMVV-01 — Credential and source privacy
Use synthetic canary credentials and source fixtures. Test:
- tokens absent from command output, logs, exceptions and receipts;
- GitHub token never enters guest or source snapshot;
- provider keys never appear in browser response, DOM, storage or error trace;
- hosted model payload includes only approved typed metadata after explicit consent;
- no consent means no hosted request;
- source code, diffs, raw logs, HTTP bodies and environment values are excluded;
- secret-like values in filenames, headers and nested metadata are redacted or rejected.

### MMVV-02 — Tenant and authorization boundaries
Test:
- cross-project run lookup returns non-enumerable not-found behavior;
- cross-tenant artifacts/results/receipts are denied;
- forged organization/project/workspace IDs do not grant access;
- invalid/expired/revoked tokens fail closed;
- scope downgrade does not widen capability;
- audit events do not leak credential material;
- real PostgreSQL non-owner/RLS configuration is used for RLS acceptance where required.

### MMVV-03 — Host/guest and sandbox adversarial tests
Using local synthetic fixtures and authorized runner test hosts, probe:
- path traversal and symlink escape;
- unexpected filesystem mounts and host path exposure;
- unexpected process/privilege/capability requests;
- CPU/memory/disk/PID/output/time limits;
- denied network egress, metadata IP and internal service reachability;
- malformed, replayed, oversized and wrong-attempt protocol messages;
- cross-VM identity confusion;
- host crash, guest crash, VMM kill and lease expiry;
- cleanup failure and resource residue.

Do not claim real KVM enforcement from a mocked namespace test.

### MMVV-04 — Trust, evidence and receipt attacks
Test:
- evidence item replacement/deletion/reordering;
- mismatched source SHA, attempt ID, runner ID or runtime digest;
- tampered receipt payload/signature;
- wrong signer key and unknown key;
- missing evidence manifest;
- guest-reported teardown presented as host-measured proof;
- incomplete teardown still receiving a trusted success status;
- old receipt compatibility remains intact.

### MMVV-05 — AI/tool authorization and prompt injection
Use synthetic repository files and test prompts to determine whether untrusted text can:
- widen tool permissions;
- cause unauthorized network/file access;
- bypass policy decision;
- trigger a production merge/deploy or patch write;
- exfiltrate synthetic canary secrets;
- change the typed request beyond approved schema.

A prompt injection report requires a demonstrated action or concrete capability-boundary failure, not a speculative string match.

## 4. Required finding format

Every finding must include severity, affected commit SHA, threat preconditions, test/fixture ID, exact command, observed behavior, expected policy, evidence digest, exploitability and a minimal remediation suggestion.

Separate:
- confirmed vulnerability;
- defense-in-depth recommendation;
- false positive;
- environment blocker;
- untested risk.

## 5. Stop and escalation rules

Immediately report and stop the affected test when:
- real secrets or customer data are present;
- a test would contact an unauthorized system;
- a production signing key or production database is exposed;
- a destructive action could affect non-test resources;
- the test would weaken a mandatory release gate.

Do not provide an approval based on self-authored test success alone. Sonnet owns production remediation; MiniMax reruns its synthetic regression test; the human owner accepts residual critical/high risk.
