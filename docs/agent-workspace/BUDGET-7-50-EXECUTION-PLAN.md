# $7.50 Model Budget and Execution Plan

> **Staffing superseded — owner decision PILOT-007 (30 November 2026).** The single production implementation agent is the Codex CLI agent defined in `docs/pilot/EXECUTION-RUNBOOK.md`; ChatGPT (GPT-6) is the review-only independent reviewer. Model names, implementer/verifier assignments, per-model budgets and per-model write scopes in this document are historical and must not be used to dispatch work. Technical requirements, security rules, gates and acceptance criteria remain in force as scheduled by `docs/pilot/IMPLEMENTATION-MASTER-PLAN.md`.

**Planning date:** 29 November 2026  
**Authority:** owner-directed operating plan for the five development agents  
**Hard ceiling:** USD 7.50 total model/API charges  
**Target:** one accepted M1 vertical slice, with bounded dashboard groundwork and complete independent V&V  
**Status:** ready for owner execution; this document does not start agents or claim tests have run

> Budget interpretation: this plan treats $7.50 as the total **model/API token** ceiling across Sonnet and all four verification agents. It does not assume that any of the other providers are free. If their use is covered by an existing subscription or included quota, that is upside; do not spend the released allocation without a reason. This amount does not purchase KVM hardware, hosted compute, storage, CI minutes, subscriptions or taxes. Use existing free CI and customer-owned/owner-authorized KVM. If $7.50 must also cover infrastructure, real KVM acceptance cannot be promised and remains BLOCKED until a suitable no-cost authorized host is available.

## 1. Executive operating decision

Use **Claude Sonnet 5.5 as the only production implementation agent**. It owns architecture redesign, product-code changes, Go CLI development, runner/control-plane integration, evidence/receipt integration, packaging changes and the dashboard implementation when the relevant API and M1 gates allow it.

Use the other four agents strictly for independent verification work:

| Agent | Primary job | May write | Must not write |
|---|---|---|---|
| Sonnet 5.5 | Product architecture and implementation | Approved production-code paths, implementation tests, implementation docs | Release/security sign-off on its own work |
| DeepSeek V4.1 Flash-1017 | CLI, runner, lifecycle and real-environment V&V | Test code, fixtures, test scripts and findings | Production CLI, runner, API or sandbox fixes |
| Gemini 4 Hydrogen | Dashboard browser, accessibility and visual QA | Browser tests, test fixtures and findings | Dashboard product components, CSS, routes or API client |
| GLM-5.3 Flash | CLI/API contract, connector compatibility and distribution V&V | Contract tests, golden transcripts, packaging tests and CI test wiring | CLI commands, connector logic or release implementation |
| MiniMax M3.1 Flash | Security, privacy and adversarial V&V | Security tests, synthetic fixtures, threat findings and test instrumentation | Production policy, sandbox, credentials, network or crypto fixes |

The four V&V agents must not quietly fix the code they are independently evaluating. A failure is returned to Sonnet as a reproducible defect with a test and evidence. Sonnet owns the product fix; the original verifier reruns the failing test, and a second verifier or human checks high-risk changes.

**One production-code writer means less duplicated architecture, fewer conflicting patches, and less paid context spent reconciling model-generated alternatives.** Agents can work in parallel on separate test-only paths, but production implementation is serialized through Sonnet.

## 2. Verified API pricing

Prices below are the published standard API prices visible on 29 November 2026. All rates are USD per million tokens (MTok). Verify the live provider console before starting; provider account pricing, promotions, taxes and third-party routing can differ.

| Model / API identifier | Input | Output | Cache rate / notes |
|---|---:|---:|---|
| Claude Sonnet 5.5 — claude-sonnet-5-5 | $2.00 | $10.00 | 5m write $2.50; 1h write $4.00; read $0.10 |
| DeepSeek V4.1 Flash-1017 — API alias deepseek-flash | $0.15 off-peak / $0.30 peak | $0.60 off-peak / $1.20 peak | Cache hit $0.003 off-peak / $0.006 peak |
| Gemini 4 Hydrogen — exact ID must be confirmed in the connected Google AI Studio/agent account | $1.50 | $7.50 | Use only a small, curated visual/evidence sample; image tokens count against input |
| GLM-5.3-Flash — glm-5.3-flash | $0.15 | $0.50 | Cached input $0.03 |
| MiniMax-M3.1-Flash | $0.15 | $0.60 | Cached input $0.015 |

Primary price sources:
- Anthropic model and price details: https://platform.claude.com/docs/en/models/sonnet-5-5/overview
- Anthropic prompt-caching rules: https://platform.claude.com/docs/en/build-with-claude/prompt-caching
- DeepSeek official price list: https://api-docs.deepseek.com/quick_start/pricing/
- Google Gemini 4 Hydrogen launch/pricing: https://blog.google/intl/en-in/products/introducing-gemini-4-hydrogen/
- Z.AI official price list: https://docs.z.ai/guides/overview/pricing
- MiniMax official price list: https://platform.minimax.io/docs/pricing/overview

Model identifiers are not interchangeable across providers or aggregator gateways. Record the exact API model string and endpoint shown by the account actually used. Do not use a third-party router's displayed rate as proof of Anthropic direct API pricing.

### 2.1 What a million Sonnet tokens cost

At the published direct API rates:

- 1M input + 100K output = $2.00 + $1.00 = **$3.00**.
- 1M input + 250K output = $2.00 + $2.50 = **$4.50**.
- 1M input + 400K output = $2.00 + $4.00 = **$6.00**.
- 500K input + 250K output = $1.00 + $2.50 = **$3.50**.

This illustrates why output and repeated long prompts are the main cost risks. A million-token context window is not a target prompt size and should not be used as a reason to dump the repository into every task.

### 2.2 Cost calculation

Use the actual usage fields returned by the API. For Sonnet, calculate:

cost = (uncached_input × 2 + cache_write_5m × 2.5 + cache_write_1h × 4 + cache_read × 0.10 + output × 10) / 1,000,000

Use the actual current provider rate if the API platform has a lower contracted rate. Do not silently substitute a lower rate into the ledger until a real invoice/usage record confirms it.

The response usage record must include ordinary input, output, cache creation and cache read tokens where the provider reports them. Output includes model reasoning/thinking where the provider bills it as output. Keep actual cost and token estimates separate.

## 3. Hard budget allocation

**Budget cap: $7.50**

| Pool | Maximum | Purpose |
|---|---:|---|
| Sonnet 5.5 | **$6.00** | All production design and implementation |
| DeepSeek V4.1 Flash-1017 | $0.18 | CLI/runner/runtime verification |
| Gemini 4 Hydrogen | $0.20 | Curated browser/UI/accessibility verification |
| GLM-5.3 Flash | $0.15 | API/CLI/packaging contract verification |
| MiniMax M3.1 Flash | $0.22 | Security/privacy/adversarial verification |
| Unspent reserve | **$0.75** | Tax/FX/provider variance or one owner-approved critical re-run |
| **Total** | **$7.50** | No automatic reserve release |

The $0.75 reserve is not a sixth agent budget. It remains unused unless the owner approves a named defect/re-test and the current ledger shows that the full project will remain below the $7.50 ceiling.

### 3.1 Sonnet allocation: exactly $6.00

The token caps below are planning quotas at the standard $2/$10 rates. The cost ceiling always wins over the token quota, especially when cache writes are used.

| Sonnet stage | Work package | Input ceiling | Output ceiling | Stage cap |
|---|---|---:|---:|---:|
| S0 | Source audit, baseline map, dashboard/CLI/backend current-state inventory | 150,000 | 10,000 | $0.40 |
| S1 | Architecture decisions, dependency order, frozen task contracts | 150,000 | 20,000 | $0.50 |
| S2 | Go CLI core and command-path implementation | 400,000 | 80,000 | $1.60 |
| S3 | M1 control-plane, runner and source-acquisition integration | 400,000 | 80,000 | $1.60 |
| S4 | Evidence, teardown binding, receipt and offline-verifier integration | 200,000 | 30,000 | $0.70 |
| S5 | Packaging, compatibility fixes and bounded dashboard implementation groundwork | 160,000 | 35,000 | $0.67 |
| S6 | Targeted remediation after independent verification | 90,000 | 35,000 | $0.53 |
| **Total** |  | **1,550,000** | **290,000** | **$6.00** |

Never borrow tokens from a later stage without updating the ledger and reducing that later stage's allocation. If a stage runs out, Sonnet must stop and submit a short status with completed work, remaining blockers and the smallest next task. It must not use a larger context or keep retrying until the balance is gone.

### 3.2 Verification-agent token ceilings

| Agent | Input ceiling | Output ceiling | Max cost | Operating constraint |
|---|---:|---:|---:|---|
| DeepSeek | 600,000 | 150,000 | $0.18 off-peak | Run API usage outside provider peak windows; halve the token ceiling if peak pricing applies |
| Gemini | 80,000 | 10,600 | $0.1995 | Summarize at most 10–15 curated screenshots/page states; do not ingest full browser videos or raw logs |
| GLM | 500,000 | 150,000 | $0.15 | Consume contract fixtures, concise diffs and normalized test summaries |
| MiniMax | 800,000 | 166,600 | $0.21996 | Use synthetic attack fixtures, redacted traces and targeted changed files |
| **Total** | **1,980,000** | **477,200** | **$0.74946 (cap $0.75)** | These are upper bounds, not targets |

DeepSeek's current API price doubles during its defined peak windows. The official pricing page defines peak as 01:00–04:00 and 06:00–10:00 UTC, Monday through Friday, excluding Chinese public holidays. In India, that corresponds to 06:30–09:30 and 11:30–15:30 IST on those weekdays. Weekend use is off-peak. If the exact schedule does not fit, reduce DeepSeek token ceilings by half or accept only the $0.18 hard-dollar limit and stop early.

## 4. Spending controls before the first model call

1. Create a dedicated non-default Sonnet API workspace/key if using the Anthropic Console. Do not reuse a personal/default workspace key for this project.
2. Set that workspace's monthly spend limit to **$6.00** if the console exposes workspace spend limits for the account. Set notifications near $3.00 and $5.50. The default workspace may not support the same workspace-level limit enforcement; verify the scope in the console before assuming the cap is effective.
3. If Sonnet is accessed through another platform, configure its own hard spend cap. The Anthropic limit will not cap a third-party reseller or model gateway.
4. Keep each provider's keys in the relevant local environment/secret store only. Never paste keys into GitHub, source files, prompts, test fixtures or this document.
5. Use separate provider projects/workspaces where available so the four verification agents cannot consume Sonnet's allocated balance.
6. Before every model task, reserve its maximum estimated cost from the ledger. If the task cannot fit in the remaining pool, do not start it.
7. Reconcile provider usage after each task. Do not rely only on IDE/agent "estimated cost" display.
8. Stop when any pool reaches its cap. The owner decides whether to reduce scope or release reserve.

Anthropic workspace spend-limit guidance: https://support.claude.com/en/articles/9796807-create-and-manage-workspaces-in-the-claude-console and https://platform.claude.com/docs/en/api/rate-limits

## 5. Sonnet operating rules

### 5.1 Task prompt and context

- One task contract per Sonnet execution. No "read everything and improve it" prompts.
- Begin from the exact base SHA. Read the assigned runbook, accepted ADRs, canonical schema and only files needed for the task.
- Use targeted search and file reads. Do not paste the full repository, full lockfiles or complete historical audit reports.
- Aim for 20K–60K input tokens for a normal task. A task exceeding 80K estimated input tokens must be split or explicitly approved.
- Give Sonnet a precise objective, file allowlist, no-touch list, expected output, acceptance commands and budget ceiling.
- Require Sonnet to state assumptions and unresolved interface gaps before coding. No invented API endpoint or schema fields.
- No more than two implementation attempts for one failing task before stop-and-replan. Do not run the same tool/action repeatedly when the error is unchanged.

### 5.2 Reasoning and output control

- Start at medium effort for well-specified implementation.
- Use high effort only for cross-module design, migration, state-machine or failure-analysis tasks.
- Do not use maximum effort by default.
- Prefer patches and diffs over lengthy prose. Require concise handoff reports.
- Cap each response to the smallest useful output; for code tasks, return changed paths, rationale, tests, results and blockers.
- Do not ask Sonnet to produce documentation already present in a canonical plan. Update the relevant file once rather than generating duplicate plans.

### 5.3 Prompt caching

- Sonnet's cacheable prompt minimum is 512 tokens.
- Cache only stable instructions/contracts that are reused in the same active work window.
- Use 5-minute cache only when multiple calls reuse the exact prefix; never force caching for a one-off prompt.
- Avoid 1-hour cache writes at $4/MTok unless repeated reuse demonstrably offsets the write premium.
- Record cache creation and read tokens separately. Cache does not make an oversized prompt free.
- Do not place secrets, private repository material or customer data in cached prompts.

### 5.4 Required output from every implementation task

The task is incomplete until Sonnet provides:

- Task ID, base SHA, branch and resulting commit SHA.
- Exact changed-file inventory.
- Interfaces/schemas affected, or explicit "none".
- Commands executed, exit codes, pass/fail/skip/not-run counts.
- Local vs mocked vs integration vs real-KVM test classification.
- Known regressions and remaining blockers.
- A concise instruction for the independent verifier.
- Actual token usage and cost.

## 6. Five-agent responsibilities and handoff

### Sonnet 5.5 — implementation owner

- Audits and redesigns the product architecture within accepted ADRs.
- Owns Go CLI and runner product-code implementation, existing FastAPI control-plane integration, approved schema changes, source connectors, evidence/receipt implementation and packaging.
- Owns the Workflo dashboard product code when M1/API prerequisites are met.
- Writes implementation unit tests but does not approve its own work.
- Responds to reproducible verifier findings with minimal patches and regression tests.
- Does not change the production isolation boundary, canonical trust semantics or credential policy without explicit owner approval.

### DeepSeek — CLI/runner/runtime V&V

- Reproduce CLI and runner defects from exact commits.
- Build and run CLI/runner contract tests, cancellation/retry/recovery tests and lifecycle integration tests.
- Run M1 on a real customer-owned Linux x86_64 KVM host when available.
- Verify the real VM boot, guest handshake, source identity, execution, teardown and offline receipt path.
- Write tests/fixtures in reserved test paths only. Do not implement the fix.

### Gemini — dashboard/browser V&V

- Audit current dashboard routes and real implemented states.
- Build browser journeys, screenshots and accessibility checks against actual dashboard routes and approved APIs.
- Test empty/loading/error/401/403/429/5xx/responsive/keyboard/reduced-motion states.
- Report component/interaction defects with route, viewport, screenshot and reproduction steps.
- Do not implement dashboard components or silently alter visual styles.

### GLM — contract, CLI compatibility and distribution V&V

- Validate command behavior against CLI-PRODUCT-SPEC and golden transcripts.
- Validate API/OpenAPI schema parity, errors, idempotency and CLI-to-API field mapping.
- Test npm/pnpm/Bun/native package install, upgrade, rollback, uninstall, checksums and wrong-architecture behavior.
- Write golden tests and CI assertions, not production command or connector code.

### MiniMax — security/privacy V&V

- Run threat-led review and synthetic adversarial tests against changed boundaries.
- Test tenant isolation, credential custody, secret canaries, prompt injection boundaries, policy denial, network and filesystem controls, teardown and receipt tampering.
- Produce a reproducible severity-ranked finding with exploit preconditions and proof artifact.
- Never run tests against unauthorized third-party systems. Never change production policy to make a test pass.

## 7. 25-day target sequence

A day is a planning slot, not a promise that infrastructure or external approvals will be ready. If a required gate fails, hold the dependent phase; do not compress verification to preserve the date.

| Day | Owner | Deliverable | Exit condition |
|---|---|---|---|
| 0 | Human + all agents | Freeze budget, create provider ledgers, branch/worktrees, exact base SHA | Spend caps and task permissions are verified |
| 1 | Sonnet | Read-only audit: Go CLI state, Python CLI compatibility, runner, API, dashboard, CI | File/module map and gap list with source paths |
| 2 | Sonnet + GLM + DeepSeek | CLI behavior, M1 API/runner protocol delta, test contract | Owner-approved contract delta; no invented endpoints |
| 3–5 | Sonnet | Native Go CLI core: bootstrap, help/version, config, API client, typed errors, JSON output | Local compile/unit tests pass; Python reference untouched |
| 6–8 | Sonnet | Auth, project context, run request, idempotency, status/cancel client wiring | Contract fixtures and local integration tests pass |
| 9–11 | Sonnet | Go runner protocol/client, enroll/claim/lease/heartbeat integration against approved API | Protocol compiles and positive/negative tests pass |
| 12–14 | Sonnet | Incremental Firecracker host bridge; reuse existing Python host until Go parity is evidenced | Real KVM run possible without development fallback |
| 15–16 | Sonnet | Evidence, teardown, receipt binding and offline verifier workflow | Receipt verifies in a separate clean process |
| 17 | Sonnet + GLM | Native packaging/CLI compatibility fixes | Package artifacts and checksums reproducible |
| 18–20 | DeepSeek + GLM + MiniMax | Independent CLI, API, runner, KVM, compatibility and security V&V | Findings are evidence-backed; blocked gates remain blocked |
| 18–20 | Gemini | Dashboard browser/accessibility baseline and architecture-to-route validation | Actual route matrix; no fabricated feature states |
| 21–23 | Sonnet | Only reproducible P0/P1 fixes; one bounded repair pass | Verifiers rerun failing tests |
| 24 | All verifiers | Regression, full required CI, security and evidence review | Required gates pass or are explicitly BLOCKED |
| 25 | Human owner | Acceptance review, receipt evidence pack and next-scope decision | Release decision based on real evidence |

### 7.1 Dashboard work boundary

- Sonnet performs the dashboard architecture audit and designs the component/API boundary during Days 1–2.
- Gemini audits and tests actual dashboard routes in parallel.
- Sonnet owns production dashboard code. Gemini owns browser tests only.
- The dashboard must not invent project, runner, membership, GitHub or audit APIs that the control plane does not expose.
- Build only the shell and flows supported by the M1 contract. Full feature screens depend on real API and tenant authorization gates.
- Do not spend the M1 budget on charts, decorative animation, marketing pages or mock analytics.

## 8. Product scope locked for this budget

The $7.50 plan targets **one attempt at the narrow M1 vertical slice**, not every feature in the long-term Workflo vision. It is a budget-constrained execution target, not a guarantee that the current architecture can reach M1 within this token allowance.

### 8.1 Source-state feasibility warning

The plan is based on `main` at `68ea9db0c8b31731380c39f61f59416193e5875f`. A source-tree inventory at that SHA found:
- zero Go source files;
- no `go.mod` files and no `go.work`;
- no `apps/workflo-cli-go/`, `apps/workflo-runner-go/` or Go protocol module yet;
- an existing Python CLI (`apps/workflo-cli/`), Python Firecracker host (`worker/`), FastAPI control plane (`apps/control-plane/`) and Next.js product dashboard (`apps/dashboard/`).

This means the Go CLI and any Go runner migration are greenfield work, not a small patch. Do not assume the entire CLI, full Go runner, backend bridge, KVM integration and feature-complete dashboard can all be completed and independently verified within $7.50. The budget plan therefore prioritizes one narrow CLI-to-run vertical slice, preserves the existing Python implementation as the behavior/reference path, and requires Sonnet to stop when the stage cap is reached. The 25-day schedule is a sequencing target, not proof of feasibility.

**Scope rule:** implement the smallest Go CLI entry path and API/contract integration that can be independently verified. Do not attempt a wholesale Python-to-Go runner rewrite under this budget. Keep the existing Python Firecracker host intact until a separate Go migration slice passes contract parity and real KVM tests. If a complete real KVM path cannot be assembled with the existing host and available authorized hardware, report M1 as BLOCKED; do not substitute a mock or namespace run.

M1 means one reproducible end-to-end workflow:

1. Native Go CLI.
2. One exact, full Git commit SHA.
3. One authorized customer-owned Linux x86_64 KVM runner.
4. A fresh Firecracker microVM per attempt.
5. One pinned deterministic Python/pytest profile.
6. Bounded source/evidence handling.
7. Independently verified teardown.
8. Signed receipt with correctly bound claims.
9. Offline verification on a separate clean machine.

Not included in the M1 cost target: full four-language release, all Deep AI capabilities, full Security product mode, hosted execution fleet, autonomous patch application, all team/RBAC screens, marketplace, billing, a complete Go runner migration or a feature-complete dashboard. Their architecture and test gates remain in the longer-term roadmap.

The repository has zero Workflo-funded infrastructure budget. Real KVM verification requires customer-owned hardware or an already available, owner-authorized test runner. Tokens cannot substitute for unavailable KVM hardware. Do not label the overall project cost as $7.50 if the cost of hardware, CI, storage or paid subscriptions is being excluded; the $7.50 is the model-token spend ceiling.

## 9. Mandatory acceptance gates

- **G0 Budget:** actual model charges ≤ $7.50; no untracked calls.
- **G1 Architecture:** Sonnet's plan follows ADR-0024 and the canonical contracts; no duplicate CLI/runtime architecture.
- **G2 CLI:** command behavior, error taxonomy, auth and idempotency pass local and contract tests.
- **G3 Runner:** attempt identity, leases, cancellation, resource limits and host/guest protocol are verified.
- **G4 Real KVM:** real Firecracker boot, isolation and teardown checks run. Mocks do not satisfy this gate.
- **G5 Evidence:** source digest, evidence manifest, teardown proof and receipt claims are bound and independently verified.
- **G6 Security/privacy:** MiniMax's mandatory adversarial findings are resolved or explicitly block release; hosted prompts remain metadata-only with consent.
- **G7 Independent V&V:** each test agent submits reproducible evidence and reruns Sonnet's fixes.
- **G8 Human acceptance:** owner accepts known limitations and signs the release decision.

No green CI job or model-generated statement can waive a real-environment gate.

## 10. What not to do

- Do not let all five models independently redesign the architecture.
- Do not let DeepSeek or GLM implement production CLI/runner changes while Sonnet owns the code.
- Do not let Gemini edit production dashboard components while acting as browser verifier.
- Do not let MiniMax change production sandbox/policy logic it is asked to assess.
- Do not let Sonnet approve its own security, privacy or real-KVM claims.
- Do not ask any agent to read or summarize the entire repository for every task.
- Do not run duplicate full builds after an unchanged commit; record one immutable result and link it.
- Do not upload full logs, videos, screenshots or source files to a model when a concise test summary or targeted excerpt is enough.
- Do not expand M1 to four languages or full dashboard functionality to use the whole budget.
- Do not weaken, skip, xfail or mark continue-on-error on a failing release/security gate.
- Do not permit retry loops without a new hypothesis.
- Do not spend contingency without owner approval.

## 11. Ledger format and stop rule

Record one line per model call or provider-reported usage period:

| Field | Required value |
|---|---|
| Timestamp | UTC time |
| Agent/model/provider | Exact model ID and billing provider |
| Task ID | S0–S6, DVV, GVV, GLMVV or MMVV |
| Base/result SHA | Immutable code identity |
| Input/output | Actual token counts |
| Cache write/read | Actual token counts by cache duration |
| Cost | Provider-reported USD and calculated USD |
| Cumulative | Pool and global total |
| Evidence | PR, test report, log artifact or reviewer note |

**Hard stop:** stop all model calls if cumulative billable model usage reaches $6.75, any per-agent pool reaches its allocation, usage metering is unavailable, or the remaining budget cannot complete the next verification gate. The final $0.75 is held for billing variance and owner-approved emergencies. Do not start a task whose estimated worst-case cost does not fit in the remaining pool.

The ledger records charges, not intentions. A provider's promotional price, free-credit allowance or lower aggregator price is recorded only after it is visible in that provider's actual account usage.
