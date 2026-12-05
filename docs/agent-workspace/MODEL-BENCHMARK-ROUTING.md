# Model Benchmark Analysis and Agent Task Routing

> **Staffing superseded — owner decision PILOT-007 (30 November 2026).** The single production implementation agent is the Codex CLI agent defined in `docs/pilot/EXECUTION-RUNBOOK.md`; ChatGPT (GPT-6) is the review-only independent reviewer. Model names, implementer/verifier assignments, per-model budgets and per-model write scopes in this document are historical and must not be used to dispatch work. Technical requirements, security rules, gates and acceptance criteria remain in force as scheduled by `docs/pilot/IMPLEMENTATION-MASTER-PLAN.md`.

**Research date:** 28 November 2026  
**Purpose:** preserve published benchmark evidence and its limitations. Current operational assignments are owner-directed and are defined in [the $7.50 budget plan](BUDGET-7-50-EXECUTION-PLAN.md), not inferred from benchmark rankings.

## 1. Important scope clarification

The five models below are the coding, testing and development agents used by the Workflo team. They are **not** models offered to Workflo customers. Workflo's customer-facing AI feature is BYOK: customers configure their own provider/API credentials. Never put one of the development-agent credentials into Workflo runtime configuration.

Research focuses on terminal coding, long-horizon software engineering, automation/tool use, cybersecurity, computer use and web development. Prefer the exact model's primary model card or release note. Scores are lab-reported unless a cited source explicitly says otherwise.

## 2. Benchmark summary

| Model | Terminal/CLI evidence | Repo/SWE evidence | Automation/tool evidence | Security evidence | UI/browser evidence |
|---|---|---|---|---|---|
| DeepSeek V4.1 Flash-1017 | Terminal-Bench 4.0: **42.3** | DeepSWE v1.1: **77.0**; NL2Repo-Bench: **68.2** | Automation-Bench v1.0.6: **60.5** | No CyberGym result in this model card | Chartography w/tools: 83.0; visual evidence is not a frontend benchmark |
| MiniMax M3.1 Flash | Terminal-Bench 4.0: **38.1** | DeepSWE v1.1: **73.7**; NL2Repo-Bench: **61.2** | Automation-Bench v1.0.6: **62.8** | CyberGym: **82.2** | OSWorld 2.0: 61.7 |
| GLM-5.3-Flash | Terminal-Bench 2.1: **84.3** | DeepSWE v1.1: **63.4**; NL2Repo: 56.3 | Toolathlon Verified: **78.4**; AutomationBench v1.0.6: **48.8** | No directly comparable cyber benchmark result found in the cited primary source | OfficeQA Pro/Chartography results are document/chart tasks, not frontend UX |
| Gemini 4 Hydrogen | Terminal-Bench 4.1 cheating-adjusted: **57.0%** | SWE-sweep: **13.5%** | AutomationBench-AA: **76.1%** | No directly comparable CyberGym result in this model card | OSWorld-2.1 offline subset: **77.6%**; vendor explicitly lists web development as intended use |
| Claude Sonnet 5.5 | No directly comparable Terminal-Bench score recorded in this benchmark set | No comparable Workflo-specific repo/SWE score recorded here | No comparable automation score recorded here | No comparable CyberGym result recorded here | No comparable OSWorld result recorded here |

## 3. What the numbers do and do not mean


### MiniMax Automation-Bench score discrepancy

The MiniMax official model card currently reports **62.8** for Automation-Bench v1.0.6 in its comparative table. A secondary measured-score index reports **62.2** for MiniMax M3.1 Flash as of 12 November 2026, while another secondary November 8 table also reported 62.8. The available sources do not explain whether this reflects a score revision, task-set/configuration difference or tracker snapshot. For routing, quote the primary model-card value as **vendor-reported 62.8**, record the secondary 62.2 discrepancy, and do not treat a 0.6-point margin over DeepSeek as decisive. Workflo's same-harness calibration must decide the practical assignment.

Sources:
- Primary model card: https://huggingface.co/MiniMaxAI/MiniMax-M3.1-Flash
- Secondary measured index snapshot: https://benchgap.net/b/automationbench/current
- Secondary November snapshot: https://aicost.tools/benchmarks/automationbench/

### Terminal benchmarks are version-specific

- DeepSeek reports Terminal-Bench **4.0** under the Claude Code harness.
- MiniMax reports Terminal-Bench **4.0** under Codex 0.149.1.
- Gemini reports Terminal-Bench **4.1**, with a cheating-adjusted result.
- GLM reports Terminal-Bench **2.1**.

Do not compare 84.3 on Terminal-Bench 2.1 with 42.3 on Terminal-Bench 4.0 as if they were on the same test. The benchmark version, tasks, harness, tooling and scoring are different.

### DeepSWE is not interchangeable with every SWE benchmark

DeepSWE v1.1 tests long-horizon software-engineering work in real codebases. The cited primary sources use different harnesses:
- DeepSeek: Mini-SWE-V2.
- MiniMax: mini-SWE-agent 2.4.5, 512K context.
- GLM: vendor reports DeepSWE v1.1; its public result page describes the benchmark result.
- OpenAI: DeepSWE v1.1, Luna max effort.

Do not call this SWE-bench Verified or SWE-bench Pro. The exact benchmark name must remain attached to every number.

### Automation benchmarks differ

- DeepSeek and MiniMax both report Automation-Bench v1.0.6 in the comparative table.
- GLM reports AutomationBench v1.0.6 in the Z.ai model release.
- Gemini reports AutomationBench-AA, a separate evaluation surface.

MiniMax's 62.8 and DeepSeek's 60.5 are the closest same-benchmark comparison in the available source set. MiniMax leads that published table by 2.3 points. This supports automation/tool-orchestration work, not automatic superiority in every agent task.

### CyberGym is not a security certification

MiniMax reports 82.2 on CyberGym. This is a benchmark result, not evidence that its generated security fixes are correct, safe or complete. Every Workflo security finding needs a reproducible test, independent review and a controlled authorized fixture.

### Frontend/UI evidence is limited

Gemini's model card explicitly lists web development and rapid agentic workflows as intended usage. Its OSWorld/AutomationBench results support computer-use and workflow work. They do not directly measure typography, accessibility, visual hierarchy or frontend code quality. Gemini should be calibrated on Workflo's actual dashboard tasks and screenshots/browser tests.

GPT-6 Luna appeared in the previous benchmark study. It is not part of the current operational five-agent assignment; current backend, API and production implementation authority is Sonnet 5.5. The historical GPT-6 result is retained only as benchmark provenance and must not be used to dispatch current Workflo tasks.

## 4. Current role interpretation

Operational authority is set by the owner-directed $7.50 model budget plan. The current five-agent split is not a claim that the implementation model wins every benchmark or that verifiers are incapable of coding.

### Claude Sonnet 5.5 — sole production implementation owner
- Assigned by the product owner to avoid overlapping production writers and to centralize architecture, CLI and redesign decisions.
- The relevant control is its published token pricing and the user's available $7.50 budget, not an unsupported benchmark ranking.
- Workflo-specific bounded calibration is required before a Tier 2 implementation task.
- No Sonnet self-approval for security, privacy, KVM or release acceptance.

### DeepSeek V4.1 Flash-1017 — systems and real-KVM V&V
- Published repository/terminal performance makes it suitable to reproduce multi-step CLI/runner failures and build lifecycle test harnesses.
- It is a verifier, not the production CLI or runner implementer in the current operating model.
- Real Firecracker claims require real KVM evidence; the model's benchmark result cannot replace that.

### GLM-5.3 Flash — API/CLI contract and distribution V&V
- Published Toolathlon/terminal evidence supports structured contract and tool-flow verification.
- It verifies actual command output, schema mapping, connector permissions and install/package behavior.
- It does not own command or connector production code.

### MiniMax M3.1 Flash — security/privacy/adversarial V&V
- Published CyberGym and automation results support adversarial test construction and structured security review.
- Benchmark results do not establish exploitability, product security or correctness of a proposed mitigation.
- It produces synthetic tests and reproducible findings; Sonnet implements fixes and a human reviews sensitive outcomes.

### Gemini 4 Hydrogen — dashboard/browser/accessibility V&V
- Published AutomationBench/OSWorld results and vendor-stated web-development use support browser and workflow evaluation.
- It tests only actual dashboard routes and synthetic test accounts.
- It does not own production dashboard components, routes, styles or API clients in this budget model.

Benchmark scores are prior evidence, not permission grants. See the role-specific [calibration protocol](MODEL-CALIBRATION-PROTOCOL.md). Do not compare Terminal-Bench versions or vendor harnesses as if they were a common Workflo test.

## 5. Primary sources and provenance

1. DeepSeek V4.1 Flash-1017 model card and technical report:  
   https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1017  
   Relevant: DeepSWE v1.1, Terminal-Bench 4.0, NL2Repo-Bench, Automation-Bench v1.0.6 and stated harness details.

2. MiniMax M3.1 Flash official model card:  
   https://huggingface.co/MiniMaxAI/MiniMax-M3.1-Flash  
   Relevant: Automation-Bench v1.0.6, Terminal-Bench 4.0, DeepSWE v1.1, CyberGym and evaluation notes.

3. Z.ai GLM-5.3-Flash official announcement:  
   https://z.ai/blog/glm-5.3-flash  
   Relevant: Terminal-Bench 2.1, DeepSWE v1.1, Toolathlon Verified and AutomationBench v1.0.6. Vendor-reported results.

4. Google DeepMind Gemini 4 Hydrogen model card:  
   https://deepmind.google/models/model-cards/gemini-4-hydrogen/  
   Relevant: SWE-sweep, Terminal-Bench 4.1, AutomationBench-AA, OSWorld-2.1 and intended usage including web development.

5. OpenAI GPT-6 Sol and Luna release:  
   https://openai.com/index/introducing-gpt-6-sol-and-luna/  
   Relevant: DeepSWE v1.1, computer-use positioning and cost-per-task comparison.

6. Independent AutomationBench measured-score index (secondary cross-check; lab-reported input values):  
   https://benchgap.net/b/automationbench/current

7. Independent Terminal-Bench 2.1 leaderboard context (secondary):  
   https://llmbenchmark.ai/benchmarks/terminal-bench-2-1

## 6. Workflo-specific calibration is mandatory

Before any agent receives broad write permissions:
- run a common repository audit task;
- run a small multi-file bug fix task;
- run one test-writing task;
- run one contract-preservation task;
- run specialization tasks matching the assigned domain;
- compare results on the same SHA, same tools, same tests and same budget class;
- score functional correctness, regression safety, scope discipline, test quality and maintainability;
- disqualify any attempt that leaks secrets/source, weakens a security gate or changes protected contracts without approval.

A benchmark is only a routing prior. The Workflo calibration result decides whether a model gets a given permission level.
