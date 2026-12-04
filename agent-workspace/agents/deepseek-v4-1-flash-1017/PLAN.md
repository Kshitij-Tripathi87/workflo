# DeepSeek V4.1 Flash-1017 — legacy plan pointer

> **Staffing superseded — owner decision PILOT-007 (30 November 2026).** The single production implementation agent is the Codex CLI agent defined in `docs/pilot/EXECUTION-RUNBOOK.md`; ChatGPT (GPT-6) is the review-only independent reviewer. Model names, implementer/verifier assignments, per-model budgets and per-model write scopes in this document are historical and must not be used to dispatch work. Technical requirements, security rules, gates and acceptance criteria remain in force as scheduled by `docs/pilot/IMPLEMENTATION-MASTER-PLAN.md`.

> This file is retained for link compatibility only. Do not use its former content or ownership statements.

**Authoritative runbook:** [Agent 01 — Go CLI core, customer runner and execution runtime](https://github.com/Kshitij-Tripathi87/workflo/blob/main/docs/agent-workspace/agents/01-deepseek-native-cli-runner.md).

**Binding language decision:** [ADR-0024 — Native Go CLI and incremental Go runner migration](https://github.com/Kshitij-Tripathi87/workflo/blob/main/docs/adr/ADR-0024-native-go-cli-and-runner.md).

Read the canonical workspace README and operating model before accepting tasks. DeepSeek owns Go CLI core/runtime and customer runner implementation; it does not own the CLI command handlers/connectors, policy engine or control-plane business logic.
