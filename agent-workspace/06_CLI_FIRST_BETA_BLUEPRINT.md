# CLI-first beta blueprint

> **Staffing superseded — owner decision PILOT-007 (30 November 2026).** The single production implementation agent is the Codex CLI agent defined in `docs/pilot/EXECUTION-RUNBOOK.md`; ChatGPT (GPT-6) is the review-only independent reviewer. Model names, implementer/verifier assignments, per-model budgets and per-model write scopes in this document are historical and must not be used to dispatch work. Technical requirements, security rules, gates and acceptance criteria remain in force as scheduled by `docs/pilot/IMPLEMENTATION-MASTER-PLAN.md`.

> **Superseded compatibility page.** This file is retained so existing links continue to resolve. It is not an implementation instruction source.

The current, authoritative Workflo engineering plan is in [docs/agent-workspace/README.md](../docs/agent-workspace/README.md).

**Read the canonical document:** [docs/agent-workspace/MILESTONE-01-NATIVE-CLI-FIRECRACKER-RECEIPT.md](../docs/agent-workspace/MILESTONE-01-NATIVE-CLI-FIRECRACKER-RECEIPT.md)

Use the accepted Go decision in ADR-0024 and the current CLI, API, architecture and release specifications; do not follow any stale Rust recommendation.

## Binding decisions

- The accepted language decision is [ADR-0024](../docs/adr/ADR-0024-native-go-cli-and-runner.md): Go for the native CLI and incremental customer-runner host migration. The FastAPI control plane and fit-for-purpose guest adapters remain.
- The authoritative five-agent split is three CLI agents (DeepSeek, GLM, MiniMax) and two platform agents (Gemini frontend, GPT-6 backend).
- The full model-specific plans live under [docs/agent-workspace/agents/](../docs/agent-workspace/README.md#10-agent-runbooks).
- This legacy page must not be used to assign work if it conflicts with the canonical documents above.
