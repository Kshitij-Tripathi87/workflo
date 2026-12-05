# Superseded — DeepSeek V&V runbook

> **Staffing superseded — owner decision PILOT-007 (30 November 2026).** The single production implementation agent is the Codex CLI agent defined in `docs/pilot/EXECUTION-RUNBOOK.md`; ChatGPT (GPT-6) is the review-only independent reviewer. Model names, implementer/verifier assignments, per-model budgets and per-model write scopes in this document are historical and must not be used to dispatch work. Technical requirements, security rules, gates and acceptance criteria remain in force as scheduled by `docs/pilot/IMPLEMENTATION-MASTER-PLAN.md`.

The former DeepSeek Go CLI and runner implementation plan is superseded by the Sonnet-only production implementation model.

Use the active verification instructions here:

- [DeepSeek CLI, runner and real-KVM V&V](01-deepseek-cli-runner-vv.md)
- [Sonnet 5.5 production implementation lead](05-sonnet-5-5-implementation-lead.md)
- [Budget and execution contract](../BUDGET-7-50-EXECUTION-PLAN.md)

DeepSeek may write only its reserved verification tests, fixtures and findings. It must not modify production CLI, runner, control-plane or sandbox code. Do not follow implementation work packages in historical copies of this file.
