# Workflo Documentation Index

## Current A-to-Z product and engineering plan

The following documents form the current product-to-implementation-to-test plan, prepared against repository head 5d40f7cc3b822db8101bf6d0ffa3d100ef0433bb on 14 December 2026.

Read them in this order:

1. [Workflo Product Requirements Specification](product/WORKFLO-PRODUCT-SPEC-V1.md) — product definition, production and non-production scope, personas, user journeys, 22 feature areas, detailed feature requirements, outcomes and acceptance rules.
2. [Workflo Implementation Master Plan V2](engineering/WORKFLO-IMPLEMENTATION-PLAN-V2.md) — verified current-state assessment, architecture boundaries, canonical data model, 18 dependency-ordered phases, work packages, file ownership, six-day first QA vertical slice, blockers and release gates.
3. [Workflo Master Test Case Catalogue](quality/WORKFLO-TEST-CASE-CATALOG-V1.md) — 259 individually identified acceptance cases with fixtures, actions, expected results and evidence levels.
4. [Workflo Test Execution and Evidence Runbook](quality/WORKFLO-TEST-EXECUTION-RUNBOOK.md) — exact repository test commands, suite ordering, environment classes, end-to-end journeys, evidence format and release gate computation.
5. [Workflo Product-to-Code-to-Test Traceability Index](quality/WORKFLO-TRACEABILITY-INDEX.md) — maps every feature and non-functional requirement to phases, source ownership and test IDs (259 test cases and 23 fixture definitions).
6. [Workflo Work-Package and Acceptance Templates](engineering/WORKFLO-WORK-PACKAGE-TEMPLATES.md) — reusable implementation contract, PR description, test-case record and task evidence report templates.
7. [Workflo Production Readiness and Public Beta Exit Plan](release/WORKFLO-PRODUCTION-READINESS-AND-BETA-EXIT-PLAN.md) — mandatory deployment topology, G0–G14 production gates, KVM/security/receipt acceptance, full-stack journeys, operations/recovery, evidence bundle, rollout safeguards and signed Go/No-Go requirements.

## Important status rules

- These documents define target behaviour and required tests. Creating them does not implement features or execute tests.
- The current product maturity is stated in the product specification and implementation plan. Do not treat planned UI areas as existing product functionality.
- A test ID is a required acceptance case, not proof that a test function already exists or passed.
- Public beta is NO-GO until the Production Readiness and Beta Exit Plan is satisfied, including the real KVM Gate B, independent receipt verification, production operations and explicit owner approvals.
- Every result must name exact source SHA, environment class, command, exit code, case counts, artifacts and digests.
- NOT_RUN, SKIPPED and BLOCKED do not satisfy mandatory gates.
- Firecracker/KVM remains the only strict production execution boundary under ADR-0022. Docker and namespace/bwrap are development/CI only.
- Production verification is part of Workflo's product scope, but it is a separately policy-controlled, read-only-by-default observer workflow. It is not arbitrary application test execution against production.
- Execution, QA and Trust remain separate results.
- The current docs PR is a draft documentation change. It does not merge, deploy, release or change application code.

## Product guide, workflows and final plan (integrated 21 December 2026)

Integrated and re-baselined against `main` at `c3c8441` (each file carries an integration note marking corrections):

1. [Product, Architecture and Run Guide](product/WORKFLO-PRODUCT-ARCHITECTURE-RUN-GUIDE.md) — why/what/for whom, system design, AI architecture, corrected agent catalogue (six closeout responsibilities; only Admission Inspector implemented), ToolGateway, repo map, exact local run steps, and status (Day 3 evidenced; Days 4–6 / release-candidate decision unrecorded). States the PILOT-007 writer authority once, pointing at `AGENTS.md`.
2. [Workflows, Agent Flows and Automations](architecture/WORKFLO-WORKFLOWS-AGENT-FLOWS-AND-AUTOMATIONS.md) — W/A/C/T workflow catalogue with Mermaid diagrams and as-built statuses at HEAD.
3. [Final Plan, Customers, Security and Scale](business/FINAL-PLAN-CUSTOMERS-SECURITY-AND-SCALE.md) — six-gate plan (Gate 0–5), customer motion, enterprise security order, scale design. Competitive claims are an unverified 20 December 2026 scan; re-check before external use.
4. [Gate 1 contract (DRAFT)](pilot/contracts/GATE-1-REAL-RUN-LOOP-CONTRACT.md) — real run loop, honestly labelled development-only; NOT_STARTED, owner decisions D1–D5 open.

## Existing specifications and decisions

The A-to-Z plan is additive and consolidates current intent. It does not silently supersede accepted ADRs or claim historical blueprints as current implementation evidence.

Useful existing references:
- [Product boundaries](../PRODUCT_BOUNDARIES.md)
- [Security invariants](security-invariants.md)
- [Architecture Decision Records](adr/README.md)
- [Pilot implementation master plan](pilot/IMPLEMENTATION-MASTER-PLAN.md)
- [Production closure report](pilot/PRODUCTION-CLOSURE.md)
- [Pilot execution runbook](pilot/EXECUTION-RUNBOOK.md)
- [Engineering blueprint](blueprint/README.md)

When two documents conflict, follow the authority and precedence defined in the current implementation plan and the repository's accepted decisions. Record unresolved conflicts rather than silently choosing the most optimistic interpretation.
