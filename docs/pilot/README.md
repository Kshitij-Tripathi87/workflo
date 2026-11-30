# Workflo Pilot

The first BYOC SaaS pilot is governed by the following documents:

1. [24-Day Implementation Plan](PILOT-24-DAY-IMPLEMENTATION-PLAN.md) — scope, architecture boundaries, multi-tenant identity, workstreams, day-by-day delivery, prerequisites, evidence and acceptance gates.
2. [CLI Stabilization and Environment Readiness](CLI-MILESTONE-ACCEPTANCE-PLAN.md) — Windows PATH/toolchain checks, GitHub and service access, PostgreSQL migration validation, CLI/API security tests and freeze criteria.
3. [Phase 2 — Runner and Real KVM](PHASE-2-RUNNER-CONTROL-PLANE-AND-KVM-PLAN.md) — runner enrollment, assignment signing, claim/lease/fencing, strict dispatch, Firecracker, teardown, receipt and offline verification.
4. [Decision and Status Log](DECISIONS-AND-STATUS.md) — source audits, implementation increments, test evidence, limitations and current blockers.

## Status vocabulary

- NOT_STARTED: no implementation evidence.
- IN_PROGRESS: work is underway.
- IMPLEMENTED_UNVERIFIED: code exists, required behavior has not been sufficiently tested.
- MOCK_TESTED: mocked/unit behavior passed; no real infrastructure claim.
- LOCAL_INTEGRATION_TESTED: integrated local components passed; no real KVM claim.
- REAL_KVM_TESTED: actual Firecracker/KVM execution passed on an authorized host.
- OFFLINE_VERIFIED: independent offline verifier accepted the receipt/evidence against an explicit trust anchor.
- BLOCKED: a required implementation or external prerequisite is missing.
- PILOT_ACCEPTED: all gates in the 24-day plan passed and a human owner accepted the evidence packet.

A merged PR is not pilot acceptance. A mocked or namespace-based execution is not real KVM evidence. A signed receipt is not proof that software is defect-free.
