# Workflo model calibration and usage ledger

> **Staffing superseded — owner decision PILOT-007 (30 November 2026).** The single production implementation agent is the Codex CLI agent defined in `docs/pilot/EXECUTION-RUNBOOK.md`; ChatGPT (GPT-6) is the review-only independent reviewer. Model names, implementer/verifier assignments, per-model budgets and per-model write scopes in this document are historical and must not be used to dispatch work. Technical requirements, security rules, gates and acceptance criteria remain in force as scheduled by `docs/pilot/IMPLEMENTATION-MASTER-PLAN.md`.

**Status:** plan initialized; no new model call or calibration result is claimed by this documentation change.  
**Budget authority:** docs/agent-workspace/BUDGET-7-50-EXECUTION-PLAN.md

## 1. Role and calibration status

| Agent | Provider model ID | Role | Calibration | Write permission |
|---|---|---|---|---|
| Claude Sonnet 5.5 | claude-sonnet-5-5 | Production implementation | NOT_RUN | Tier 2 only per READY contract |
| DeepSeek V4.1 Flash-1017 | deepseek-flash | CLI/runner/runtime V&V | NOT_RUN | Tier 1 tests only |
| GLM-5.3 Flash | glm-5.3-flash | Contract/CLI/distribution V&V | NOT_RUN | Tier 1 tests only |
| MiniMax M3.1 Flash | MiniMax-M3.1-Flash | Security/privacy V&V | NOT_RUN | Tier 1 tests only |
| Gemini 4 Hydrogen | gemini-4-hydrogen | Dashboard/browser V&V | NOT_RUN | Tier 1 tests only |

## 2. Pool allocation

| Pool | Cap | Actual | Remaining |
|---|---:|---:|---:|
| Sonnet | $6.00 | $0.00 | $6.00 |
| DeepSeek | $0.18 | $0.00 | $0.18 |
| Gemini | $0.20 | $0.00 | $0.20 |
| GLM | $0.15 | $0.00 | $0.15 |
| MiniMax | $0.22 | $0.00 | $0.22 |
| Unspent reserve | $0.75 | $0.00 | $0.75 |
| **Total** | **$7.50** | **$0.00** | **$7.50** |

The zero actual amounts above mean no API usage is reported by this plan revision; they are not provider billing confirmations. Update from provider usage records after the first call.

## 3. Per-call ledger template

| UTC timestamp | Agent/model | Task ID | Base SHA | Input tokens | Output tokens | Cache write 5m | Cache write 1h | Cache read | USD | Cumulative USD | Evidence |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|

## 4. Acceptance and evidence ledger

| Task ID | Model | Tested SHA | Command/artifact | Result | Environment | Reviewer |
|---|---|---|---|---|---|---|
| CAL-SONNET-01 | Sonnet | NOT_RUN | NOT_RUN | NOT_RUN | NOT_RUN | Human |
| CAL-DEEPSEEK-01 | DeepSeek | NOT_RUN | NOT_RUN | NOT_RUN | NOT_RUN | Sonnet + human |
| CAL-GLM-01 | GLM | NOT_RUN | NOT_RUN | NOT_RUN | NOT_RUN | Sonnet + human |
| CAL-GEMINI-01 | Gemini | NOT_RUN | NOT_RUN | NOT_RUN | NOT_RUN | Sonnet + human |
| CAL-MINIMAX-01 | MiniMax | NOT_RUN | NOT_RUN | NOT_RUN | NOT_RUN | Human security reviewer |

## 5. Stop rule

Do not make the next model call if the remaining task pool cannot cover the worst-case estimated cost, the provider usage meter is unavailable, a prior call remains unaccounted for, or total reported spend reaches $6.75. The $0.75 reserve requires explicit human approval.
