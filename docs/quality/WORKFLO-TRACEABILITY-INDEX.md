# Workflo Product-to-Code-to-Test Traceability Index
**Document ID:** WF-TRACE-INDEX-001  
**Version:** 1.0  
**Baseline:** 14 December 2026; source head 5d40f7cc3b822db8101bf6d0ffa3d100ef0433bb

---

## 1. Purpose

This index connects product feature requirements to implementation phases, likely canonical code ownership and mandatory acceptance cases. It is the navigation and progress-control file for the Workflo A-to-Z plan.

The authoritative detail lives in:
- Product behaviour and feature requirements: ../product/WORKFLO-PRODUCT-SPEC-V1.md
- Engineering work packages and dependencies: ../engineering/WORKFLO-IMPLEMENTATION-PLAN-V2.md
- Individual acceptance cases: WORKFLO-TEST-CASE-CATALOG-V1.md
- Commands, case evidence and test procedure: WORKFLO-TEST-EXECUTION-RUNBOOK.md
- Production deployment, qualification gates and public beta Go/No-Go: ../release/WORKFLO-PRODUCTION-READINESS-AND-BETA-EXIT-PLAN.md

Test IDs are acceptance requirements, not existing test names or completed runs.

## 2. Feature traceability

| Feature | Product area | Primary implementation phases | Main code ownership | Required test cases |
|---|---|---|---|---|
| F-01 | Identity, organizations and access | P2, P12, P13, P16 | apps/control-plane/app/api/v1/auth.py, orgs.py, workspaces.py; apps/control-plane/app/db; apps/dashboard | IAM-001..IAM-009; TEN-001..TEN-008 |
| F-02 | Projects and source identity | P2, P3, P4, P6, P13, P14 | apps/control-plane/app/api/v1; apps/workflo-cli; apps/workflo-cli-go; worker | PRJ-001..PRJ-004; SRC-001..SRC-014 |
| F-03 | Environment registry and production/non-production coverage | P1, P11, P12, P14, P16 | packages/workflo-schema; apps/control-plane; worker; apps/dashboard | ENV-001..ENV-012 |
| F-04 | Policy and verification profiles | P1, P2, P3, P5, P6, P8, P11 | packages/workflo-schema; apps/control-plane; worker; apps/worker-engine | POL-001..POL-012 |
| F-05 | Workflow Builder and workflow library | P1, P8, P12 | packages/workflo-schema; apps/control-plane; apps/worker-engine; apps/dashboard | WF-001..WF-008 |
| F-06 | Agent profiles, roles and lifecycle | P1, P8, P9 | packages/workflo-schema; apps/worker-engine; apps/control-plane/app/api/v2_missions.py | AGT-001..AGT-015 |
| F-07 | Orchestrator and agent-to-agent coordination | P1, P4, P8 | apps/control-plane/app/services; apps/worker-engine/src/workflo_worker/mission; packages/workflo-schema | ORC-001..ORC-008; WF-001..WF-008; AGT-003..AGT-013 |
| F-08 | Runs, executions and lifecycle | P1, P4, P6, P7, P12, P13 | apps/control-plane/app/api/dispatch.py; apps/control-plane/app/services/dispatch_service.py; apps/dashboard; CLI clients | RUN-001..RUN-015 |
| F-09 | Sandboxing and execution isolation | P1, P4, P5, P6, P7, P16 | worker/; apps/worker-engine; packages/sandbox-isolation; development-only apps/sandbox-executor and packages/sandbox-runtime | SBX-001..SBX-020 |
| F-10 | Verification profiles and test execution | P1, P5, P6, P7, P13 | apps/worker-engine; worker/; packages/workflo-schema; CLI clients | TST-001..TST-014 |
| F-11 | Evidence, artifacts and receipts | P1, P4, P5, P6, P7, P13, P16 | packages/workflo-schema; packages/sandbox-isolation; apps/control-plane/app/api/v1/artifacts.py; verifier paths | EVD-001..EVD-008; REC-001..REC-010 |
| F-12 | Decision Engine | P1, P7, P9, P12 | existing Decision implementation (audit/locate during P0); packages/workflo-schema; apps/control-plane; apps/dashboard | DEC-001..DEC-005 |
| F-13 | Intelligence | P7, P9, P11, P12, P15 | existing Intelligence implementation (audit/locate during P0); analytics/read models; apps/dashboard | INTEL-001..INTEL-005 |
| F-14 | Memory | P1, P8, P10, P12, P16 | new scoped contracts/persistence in canonical Workflo paths; apps/worker-engine and apps/control-plane | MEM-001..MEM-006 |
| F-15 | Runner and capacity management | P1, P4, P5, P6, P16 | worker/; apps/control-plane/app/api/dispatch.py; apps/control-plane/app/db; CLI/dashboard | RNR-001..RNR-014 |
| F-16 | Budget, usage and quotas | P1, P4, P8, P11, P15 | packages/workflo-schema; apps/control-plane; apps/worker-engine; worker/ | BUD-001..BUD-007; ORC-008; AGT-009 |
| F-17 | Integrations and automation | P3, P4, P11, P14, P16 | apps/control-plane/app/api/oauth.py; connector modules; GitHub Actions; worker | INTG-001..INTG-010; SRC-005..SRC-007; SRC-014 |
| F-18 | Web App | P2, P4, P7, P8, P9, P10, P11, P12, P15 | apps/dashboard/app and apps/dashboard/lib; apps/control-plane APIs | WEB-001..WEB-006; linked feature-specific cases |
| F-19 | CLI and local tools | P1, P3, P4, P7, P13 | apps/workflo-cli (current Python); apps/workflo-cli-go (native Go target); packages/workflo-schema | CLI-001..CLI-010 |
| F-20 | Desktop preview and distribution | P7, P13, P17 | desktop app/package path tracked through its own PR; installer/provenance workflows | DESK-001..DESK-004 |
| F-21 | Observability and operations | P4, P5, P7, P8, P16, P17 | apps/control-plane; worker; deployment/workflows/runbooks | OPS-001..OPS-015 |
| F-22 | Enterprise governance and lifecycle | P2, P7, P14, P16, P17 | apps/control-plane; packages/workflo-schema; security and release automation | IAM-006..IAM-009; TEN-001..TEN-008; OPS-006..OPS-015; REL-001..REL-010 |

## 3. Non-functional requirement traceability

| NFR | Requirement | Required verification |
|---|---|---|
| NFR-01 Security | Default deny, least privilege, no silent fallback, tenant isolation | IAM/TEN/POL/RNR/SBX/AGT/ENV/INTG adversarial cases; independent security review |
| NFR-02 Integrity | Canonical schemas/digests, append-only evidence, full identity binding | CON/SRC/RUN/EVD/REC |
| NFR-03 Availability | Durable outbox, idempotency, restart and worker-loss recovery | RUN-002, RUN-004, RUN-011, RUN-012, RNR-012, ORC-008, OPS-002..OPS-005 |
| NFR-04 Performance | Measure admission, dispatch, boot, execution, evidence and teardown | OPS-009..OPS-011; record measured baselines before setting SLO |
| NFR-05 Scalability | Capacity-based scheduling, bounded queue and concurrency | RNR-008, RNR-014, BUD-002, OPS-009, OPS-010 |
| NFR-06 Privacy | Customer-controlled source/secrets; metadata-only hosted inference with consent | SRC-013, AGT-007..AGT-008, INTG-005..INTG-010 |
| NFR-07 Accessibility | Keyboard, labels, visible focus and responsive layout | WEB-003 plus browser accessibility audit |
| NFR-08 Portability | Versioned contracts and distinct platform backends | CON-005, SBX-001..SBX-020, CLI-010, DESK-001..DESK-004 |
| NFR-09 Reproducibility | Exact source, policy, workflow, profile, image and toolchain identity | SRC-001..SRC-012, POL-004, WF-004, RUN-015, TST-013 |
| NFR-10 Operability | Health, logs, metrics, alerting, backup and rollback | OPS-001..OPS-015, REL-007 |
| NFR-11 Explainability | Evidence-linked decisions and recommendations | DEC-001..DEC-005, INTEL-001..INTEL-005 |
| NFR-12 Compatibility | Additive API/schema evolution and legacy receipt verification | CON-004..CON-010, REC-009 |

## 4. Release gate traceability

| Gate | Release question | Required cases / evidence |
|---|---|---|
| G0 | Requirements, contracts and baseline are frozen | CON-001..CON-010; exact source SHA and feature map |
| G1 | Identity and tenancy are safe | IAM-001..IAM-009; TEN-001..TEN-008; real PostgreSQL RLS |
| G2 | Source and policy cannot drift | SRC-001..SRC-014; POL-001..POL-012 |
| G3 | Runner dispatch is durable and fenced | RUN-001..RUN-015; RNR-001..RNR-014 |
| G4 | Strict production sandbox is real Firecracker/KVM | SBX-001..SBX-020 on REAL_KVM; ADR-0022 |
| G5 | Application QA results are correct | TST-001..TST-014; EJ-001..EJ-005 |
| G6 | Evidence and receipt independently verify | EVD-001..EVD-008; REC-001..REC-010; OFFLINE_VERIFIED |
| G7 | Agent orchestration is bounded and safe | WF-001..WF-008; ORC-001..ORC-008; AGT-001..AGT-015 |
| G8 | Production observation is safe and correctly bound | ENV-001..ENV-012 |
| G9 | User clients are consistent and usable | WEB-001..WEB-006; CLI-001..CLI-010; cross-client journey |
| G10 | Budgets and external integrations cannot bypass policy | BUD-001..BUD-007; INTG-001..INTG-010 |
| G11 | Operations and security review are complete | OPS-001..OPS-015; independent review dispositions |
| G12 | Candidate release is reproducible and authorized | REL-001..REL-010; owner acceptance and explicit release authorization |

## 5. Test case inventory count

The version 1.0 catalogue defines **259 individually numbered acceptance cases** plus **23 versioned test fixtures**, across:
- contracts: 10;
- identity: 9;
- tenancy: 8;
- projects and source: 18;
- policies: 12;
- workflows and orchestrator: 16;
- run lifecycle: 15;
- runners: 14;
- sandbox: 20;
- test profiles: 14;
- agents: 15;
- evidence and receipts: 18;
- Decision, Intelligence and Memory: 16;
- environments: 12;
- budgets: 7;
- Web App, CLI and desktop: 20;
- integrations and privacy: 10;
- operations: 15;
- release: 10.

Total: 259.

## 6. Progress rule

For every feature, record:
- product status;
- implementation phase/status;
- PR/commit SHA;
- linked test IDs;
- mapped test file/function/command;
- last execution source SHA;
- latest status counts;
- evidence directory/digests;
- unresolved blockers;
- reviewer/owner disposition.

A feature is not ACCEPTED because a related test file exists. It is ACCEPTED only when the required case IDs have run at the correct evidence class and the gate's review requirements are satisfied.

