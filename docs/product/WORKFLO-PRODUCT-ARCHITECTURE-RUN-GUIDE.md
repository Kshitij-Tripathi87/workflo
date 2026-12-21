# Workflo: Product, Architecture and Run Guide

> **Integration note (21 December 2026).** This guide was originally prepared
> on 20 December 2026 against `sprint/five-day-product` (`8ff3f12`). It has
> since been integrated into this repository and re-baselined against
> `main` at `c3c8441cd913269363d3a966f160391edabce831` (merge of PR #141).
> Corrections made during integration are marked **[HEAD]** below. In
> particular: Sprint Day 3 *is* evidenced in this tree (see §12), both
> ToolGateway defects named in §9 are *closed* in code, and the workspace
> roles include **Lead** (§4). Nothing in this integration changes the
> production status: **production remains NO-GO**, Firecracker/Gate B has
> not passed, and real-model acceptance (`P4_ACCEPTANCE.md` Gates 4–5) is
> not established. This integration was a read-only verification against
> the tree and the committed evidence packets; the product was not re-run.

> **Writer authority (stated once).** The sole production-code writer and
> the review-only independent reviewer are defined authoritatively in
> `AGENTS.md` under owner decision **PILOT-007** (Codex CLI agent
> implements; ChatGPT (GPT-6) reviews only), recorded in
> `docs/pilot/DECISIONS-AND-STATUS.md`. Every other staffing statement in
> this repository — including older five-model plans under
> `agent-workspace/` and `docs/agent-workspace/` — is historical. Those
> documents carry superseded banners and must not be used to dispatch
> work. Technical requirements, security rules, gates and acceptance
> criteria in them remain in force as scheduled by
> `docs/pilot/IMPLEMENTATION-MASTER-PLAN.md`.

## 1. In one paragraph

Workflo verifies a declared policy against an exact revision of source code, runs the checks in an isolated environment, and returns three separate answers: did it execute, did QA pass, and can the result be trusted. It returns them with evidence that anyone can verify offline. It is CLI-first, with GitHub as the first integration, plus a dashboard for teams. Today it is a development-grade product with a working local workspace and a real admission pipeline. Production-grade isolation has not been qualified, and the repo’s own status is **production NO-GO**.

## 2. Why we need it

The repo names four problems:

- Teams ship regressions and broken contracts because schemas drift silently and break downstream consumers.
- Test environments leak data or reach external networks.
- Static linters check syntax only. They cannot observe runtime behaviour.
- Compliance auditors need tamper-evident proof that the code and the privacy boundaries were preserved.

Workflo’s answer is to turn testing into guarantees you can verify rather than claims you must believe: the run happens in a sandbox with no network, the sandbox is proven gone afterwards, and a signed receipt records what happened. The marketing line is “Ship software. Not regressions. Not risk.”

## 3. What we are building

**The product definition (PRODUCT\_BOUNDARIES.md):** Workflo verifies a declared policy against an exact revision and returns separate execution, QA and trust results with verifiable evidence.

**The three result dimensions must never collapse into one “success” badge:**

- **Execution:** queued, running, completed, failed, cancelled, interrupted, blocked, timed\_out. Authority: the control plane and the trusted runner protocol.
- **QA:** not\_evaluated, passed, failed, inconclusive, partially\_verified. Authority: a deterministic QA reconciler over validated evidence.
- **Trust:** unverified, development\_only, verification\_pending, independently\_verified, rejected. Authority: the trusted evidence, teardown and signing authority.
- **Mission** (the agent workflow): pending, ready, running, completed, failed, blocked, cancelled, timed\_out. Authority: the deterministic Mission Supervisor.

**Examples that define the semantics:**

- Tests pass in a development namespace: execution completed, QA passed, trust **development\_only**.
- A run is admitted but nothing has executed: execution queued, QA not\_evaluated, trust unverified.
- An agent finishes its analysis while the run is still queued: mission completed, but execution is still queued and QA and trust are unchanged.
- Evidence is missing or invalid: QA is inconclusive. A pass is never inferred.

**Three rules that follow:** an admitted run is not an executed run; a QA pass is not trusted isolation; an agent report is not independently verified evidence. Only the trusted host and evidence authority can advance trust.

**Scope limits for the MVP:** CLI-first, GitHub as the first integration. No autonomous merge or deploy, no dashboard expansion beyond the existing screens, no new orchestration services, no hosted GPU fleet.

**Cortex Autopilot is a different product.** The `frontend/` and `backend/` folders in the same repo belong to it. Do not extend or archive them as part of Workflo.

## 4. For whom

- **Developers and engineers** are the main audience. They submit exact commits for verification. Only the Developer role submits runs.
- **Owners and Admins** create projects, configure repositories and pin the verification policy. Only Owner and Admin pin dispatch policies.
- **Reviewers** inspect run history, QA results and evidence.
- **Security, compliance and auditors** verify a receipt offline with a public key, without having to trust Workflo.
- **Buyers:** enterprise engineering organisations. The first step is a controlled, self-hosted pilot with trusted design partners. The marketing site goal is booking demos and enterprise leads.

## 5. System design

**The flow, end to end:**

```text
Dashboard / CLI
   -> Authenticated Control Plane (FastAPI)
        PostgreSQL: organisations, projects, policies, runs, attempts,
                    missions, events, evidence references
   -> Admission + deterministic Mission Supervisor
        immutable policy, profile registry, typed mission,
        capability grant, budget manager
   -> Authorised runner (development runner today; Firecracker runner is the target)
        exact source revision, fixed verification profile,
        bounded ToolGateway, approved deterministic tests
   -> Evidence collection + deterministic QA reconciler
   -> Run history, mission activity, QA and evidence in the dashboard
```

**Component ownership:**

- `apps/control-plane`: identity, tenant scope, policy, admission, durable lifecycle and API authority. FastAPI over PostgreSQL with a transactional outbox. SQLite and in-memory queues are for development and tests only.
- `packages/workflo-schema`: canonical versioned contracts (Pydantic models and generated JSON Schema).
- `apps/dashboard`: the Next.js product dashboard (the existing screens only).
- `apps/workflo-cli` (Python) and `apps/workflo-cli-go` (native client, in migration): the command-line clients.
- `worker/`: the customer-host runner, the Firecracker/KVM foundation. It is not wired end to end and Gate B has not passed.
- `apps/worker-engine`: the guest-side execution engine, with deterministic checks, the ToolGateway and the optional local-model runtime.
- `apps/sandbox-executor`, `supervisor/`, `packages/sandbox-runtime`: development and CI execution only (Docker and namespaces). Never a fallback for strict production runs.
- `packages/cortex-auth`: the Python identity and device-flow client used by the Python CLI.

**One authoritative lifecycle lives in the control plane.** Browsers and agents are never lifecycle authorities.

**Identity and access.** Users sign up and get an organisation and a project. Sign-in is by password through the dashboard (an opaque cookie that references an encrypted PostgreSQL session) or by the OAuth device flow (RFC 8628) for the CLI, approved in the browser. Access tokens are signed, refresh tokens are one-time with family revocation on reuse, and API keys exist for projects. Roles are Owner, Admin, Developer and Reviewer.

**Tenancy and data protection.** PostgreSQL row-level security with forced policies on 18 of 24 tables. Six tables still lack it (see section 12). Secrets and stored hashes are envelope-encrypted per organisation. Redis holds shared login quotas. Production start-up guards refuse weak configuration.

**Two API generations.** `/v1` is the existing API. `/v2` already exists for dispatch and runners: idempotent run admission, durable dispatch with attempt fencing, runner enrolment, claims, heartbeats, events and teardown. Runners authenticate with signed Ed25519 tokens and a replay table.

## 6. Isolation, evidence and receipts

**Two execution profiles, never confused:**

- **Development:** a Docker or namespace sandbox. Useful for local runs and CI. Receipts from it are labelled non-microVM, and the trust result is development\_only.
- **Production target (ADR-0022):** one Firecracker microVM per run attempt, with a pinned Firecracker and jailer, a fresh writable disk, no host mounts, and no fallback. A worker without KVM or with an unapproved image is ineligible and the run stays pending or fails with an explicit infrastructure reason. Gate B is the acceptance test for this boundary, and it has not passed.

**What a development run does (Phase 1):**

1. Accept a repository URL (https, git, ssh only) and an optional commit.
2. Mount a size-limited tmpfs and clone into it with no network inside the container.
3. Start a container with no network, memory and CPU limits, a read-only root filesystem and tmpfs at `/workspace`.
4. The worker engine runs the repo’s own tests plus the security probes and emits a structured report.
5. A **canary** tries outbound HTTPS and must fail, which proves network isolation.
6. **Teardown** kills the container, unmounts the tmpfs and independently verifies both are gone.
7. An Ed25519-signed **receipt** records the report, the canary result, the teardown proof and the lifecycle events.

**Test tiers:** `--test` is the surface tier, `--deep-test` and `--aggressive-test` are the higher tiers that use the local model runtime, and `--security` (tenant isolation, network isolation, canary) always runs and combines with whichever functional tier you choose.

**Verification.** `workflo verify` checks a receipt offline against a trusted public key and an evidence bundle. Exit code 0 means valid and 1 means tampered. Receipt format v5 is the target. A teardown verdict is one of VERIFIED\_CLEAN, VERIFICATION\_FAILED, CLEANUP\_INCOMPLETE or UNKNOWN.

## 7. AI architecture

The design is deliberately conservative: **deterministic first, models second, and no agent holds any authority.**

- **Layer 1, deterministic engine (works today):** admission checks, test execution, probes, QA classification and evidence hashing. No model is involved.
- **Layer 2, governed agent runtime:** typed missions, a profile registry, short-lived capability grants, budgets, and a ToolGateway that every tool call must pass. Missions are compiled and scheduled by a deterministic supervisor, not by an LLM.
- **Layer 3, local models (opt-in, gated):** the release backend is llama.cpp (`llama-server`) with GGUF files. A release model set is one base model plus three adapters: `test-gen`, `reasoning` and `reporting`, each identified by SHA-256, and a digest-pinned runtime image. The runtime verifies all four files, binds to loopback, discovers the exact three adapters and tears down its process and state when the stage ends. Missing files, hash drift, malformed generation, unsafe paths or teardown failure all fail closed. It is not Ollama or vLLM.
- **Hosted inference is out of scope.** The repo says not to claim hosted source privacy until enforcement is proven. The CLI still defaults to direct inference, and the privacy finding for that is open.
- **Real-model acceptance (`P4_ACCEPTANCE.md`) is not established** for the release candidate. Treat the deep and aggressive tiers as not yet accepted.
- **No chain-of-thought is stored.** Only action type, bounded summary, digests, status, duration and resource counters are persisted.

The project also began as a DataHub hackathon entry, and a `workflo-datahub` package for metadata and lineage is still in the repo. I did not verify whether it is in the current MVP scope.

## 8. Agents: definitions

**The closeout design is one governed runtime with one deterministic workflow, not a fleet of autonomous agents.** [HEAD] The six closeout responsibilities below are a *responsibility breakdown of that one runtime* — they are **not** six implemented agents. Only one profile exists in code today (see the status column). The canonical role vocabulary in code is the `AgentRole` enum in `packages/workflo-schema/src/workflo_schema/contracts/agentic.py` (`mission_supervisor`, `ingestor`, `executor`, `explorer`, `test_designer`, `browser_probe`, `security_probe`, `judge`, `notary`), and the target role catalogue is §8.1 of `docs/architecture/WORKFLO_MVP_ARCHITECTURE_V1.md` (run orchestrator, repository analyzer, test planner, QA probe agent, evaluation judge, security policy gate, patch proposer, evidence verifier, signer). The AI & Agents preview page has been aligned to this status table.

| Closeout responsibility | What it owns | Status at HEAD |
| --- | --- | --- |
| **Mission Supervisor** | Builds and sequences the admitted mission; owns the task lifecycle; cannot grant more than the policy allows. Deterministic service, not a model (`mission_supervisor` role). | **BUILT** — deterministic supervisor in `apps/worker-engine/src/workflo_worker/mission/supervisor.py`, evidenced 14 Dec 2026 (`docs/pilot/evidence/SPRINT-DAY-3/`) |
| **Admission Inspector** | Verifies that the run, attempt, policy and admission event are consistent. Read-only. | **BUILT — the only enabled profile:** `admission-inspector@1.0.0` (role `ingestor`, tool `admission.read`, no model) in the Workflo-owned registry (`mission/registry.py`) |
| **Source Ingestor** | Acquires the exact configured revision through an approved source adapter. Read-only source access. | **PLANNED** — no profile; the Day 3 mission reads only the server admission projection, never checkout source |
| **Test Executor** | Launches the fixed, approved verification profile in the development runner. Executes only what the profile declares. | **PLANNED** as a governed profile — the development sandbox runner exists separately (see §6), but is not yet launched through a Test Executor profile/grant |
| **QA Reconciler** | Interprets structured test reports and classifies infrastructure problems. Deterministic. Owns the QA classification. | **PLANNED** — QA outcome exists as a separate result dimension, but no reconciler profile is registered |
| **Evidence Collector** | Hashes, classifies, binds and persists outputs. Metadata and artifact intake only. | **PARTIAL** — host evidence collection exists in the development pipeline; the governed Evidence Collector *profile* is not registered |

**What defines an agent (the `AgentProfileV1` contract):** profile id and version, role, a digest of its runtime bundle, entrypoint, the task types it accepts, digests of its input and output schemas, the tool ids it may use, which roles it may delegate to, an optional model profile and model artifact digests, a budget, and who created it. Profiles live in an immutable, digest-addressed registry that Workflo owns.

**The rules for every agent:**

- Typed inputs and outputs, and statically registered tools.
- Capability grants are scoped to the run, attempt and task, and they expire.
- Budgets clamp to the lowest of the policy, mission, profile and task ceilings.
- Unknown tools, paths, endpoints and roles are denied.
- No agent can change its own registry entry, policy, grant, budget, run state, QA result, trust state or receipt.
- No parallel multi-agent execution in this closeout.

**The first and only supported mission is `admission_consistency_v1`.** It reads the server’s admission projection for the run, checks run, project, attempt, commit and policy binding, recomputes the canonical policy and admission-event digests, verifies the attempt binding, confirms that an admission-only record does not claim execution, QA success, trust or a receipt, and then produces a bounded typed report with an evidence reference.

**[HEAD — agents screen correction.]** Earlier external mockups named four "agents" — Test Runner, Security Prober, Isolation Canary and Receipt Signer. Those names are **retired**: they were pipeline-stage labels, not governed roles, and must not be used in any screen, demo or sales material. The correct catalogue is the status table above: six closeout responsibilities, of which only the Admission Inspector is an implemented profile. Two further facts govern any future UI:

- **The production dashboard has no Agents screen, by design.** The Day 3 brief (§4) requires the mission panel inside the existing Runs detail only — no new navigation section, Agent Builder or workflow canvas. The production dashboard (`apps/dashboard/app/Dashboard.tsx`) implements exactly that: an "Agent missions" panel showing mission state separately from Execution/QA/Trust/Receipt.
- The standalone "AI & Agents" page exists only in the download/preview console (`apps/dashboard/app/PreviewConsole.tsx`, "Local check planner"). It has been corrected to list the six responsibilities with their real status instead of implying a fleet of agents.

The canary and receipt signing remain what they always were — a host-observed isolation probe and an isolated host signing step (§6, §9) — not agents.

## 9. Tool calling

**There are five governed tools:** `http_get`, `http_post`, `read_log`, `list_files` and `read_file`. They run inside the sandbox and are the only boundary between an agent and the outside world.

**How they are constrained:**

- HTTP may reach only hosts ending in `.workflo.internal`. The network rules enforce the same limit at packet level, so the allowlist is defence in depth rather than the only gate.
- File tools read only under `/workspace` and `/workflo/artifacts`, and require absolute paths.
- Arguments and results are size-bounded: 64 KB for HTTP previews, 200 log lines or 16 KB for logs, and at most 500 listed files.
- Every call, allowed or denied, is written to a JSONL record. The host ingests those records into a hash-chained evidence ledger, so the set of calls an agent made is provable afterwards.

**The trust model:** agent tool records are self-reported by the sandboxed process and notarised by the host. A compromised agent can omit its own records, but it cannot forge host-observed evidence (isolation probes, canary, teardown), tamper with the ledger or sign a receipt. Host-observed evidence is the stronger claim.

**[HEAD] Both Day 3 prerequisite defects are closed in the current tree:** `_SafeRedirectHandler` in `apps/worker-engine/src/workflo_worker/agent_tools.py` revalidates every redirect hop against the same allowlist before the redirected request is sent, and `_read_file` now rejects files above `MAX_HASH_FILE_BYTES` and hashes incrementally in bounded chunks in a single pass (no whole-file reread). Sprint Day 3 acceptance required both regressions closed, and the Day 3 evidence packet records the agent/adversarial suite passing (254 tests). Closure in code is not independent security review of the boundary; that review remains outstanding.

**Planning.** The demo uses a deterministic ToolGateway run plus a scripted planner. A configured model can be used optionally. The Day 2 local admission agent makes one fixed read through the gateway, uses no model and accepts no commands from its input file.

## 10. Repository map

- `apps/control-plane`: API and identity. `apps/dashboard`: web UI.
- `apps/workflo-cli`, `apps/workflo-cli-go`: CLIs. `apps/validation-cli`, `apps/agent-cli`: supporting tools.
- `apps/worker-engine`: guest engine, ToolGateway, model runtime. `worker/`: Firecracker host foundation.
- `apps/sandbox-executor`, `supervisor/`, `packages/sandbox-runtime`, `packages/sandbox-isolation`: development isolation, canary, receipts.
- `packages/workflo-schema`: contracts. `packages/cortex-auth`: identity client. `packages/probe-engine`: security probes.
- `workflo-ai-integration`: the llama.cpp model router and generation-safety layer.
- `docs/adr`: architecture decisions. `docs/pilot`: contracts, plans, evidence. `scripts/`: the local launcher and helpers.
- `frontend/` and `backend/`: Cortex Autopilot, not Workflo.

## 11. How to run it

### A. Try the CLI from source (quickest, safe)

Needs Python 3.11+ and Git. From the repo root:

```bash
python -m venv .venv && source .venv/bin/activate
python -m pip install -e packages/workflo-schema -e packages/workflo-utils \
  -e packages/sandbox-isolation -e packages/sandbox-runtime -e supervisor \
  -e packages/probe-engine -e packages/cortex-auth \
  -e apps/sandbox-executor -e apps/workflo-cli
workflo --version
workflo run --path apps/worker-engine/tests/fixtures/sample_repo --test --dry-run
```

The dry run validates the plan without starting a sandbox. `workflo run-dev` uses the Linux development profile and issues an offline-verifiable receipt v5. Verify a receipt with `workflo verify --receipt <file> --pubkey <pem> --evidence <dir>`.

### B. The shared workspace (dashboard plus control plane, local)

Needs a private Linux x86\_64 machine, an unprivileged user, Python 3.12 with venv, Node 24 with npm, OpenSSL 3 and Chromium system libraries. It uses synthetic data and does not use Docker.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r scripts/requirements-local.txt
.venv/bin/python -m playwright install chromium
(cd apps/dashboard && npm ci && NEXT_TELEMETRY_DISABLED=1 npm run build)
.venv/bin/python scripts/local_workflo.py
```

1. Wait for the HTTPS readiness line, then open `https://127.0.0.1:3247`. The certificate is self-signed and valid for one day.
2. Read the generated owner credentials from `~/.local/state/workflo-five-day/owner.json` privately. Keep that file out of screenshots, Git and chat.
3. Sign in, open **Projects**, and check that the project UUID matches the file.
4. Sign out, stop with Ctrl+C, restart the same way and confirm the project persists.

It starts four local services: PostgreSQL (port 55472), Redis (56372), the API over HTTPS (8247) and the dashboard through its ingress (3247).

**Repeatable checks:** `scripts/local_workflo.py --smoke` runs a browser check of sign-in and sign-out. With the launcher running, `scripts/local_journey.py` creates synthetic Owner and Developer accounts, pins a policy, submits an exact commit and exercises admission. In the Runs view you can export an admission record and check it with `scripts/local_admission_agent.py <file>`.

**Recovery:** all state lives in `~/.local/state/workflo-five-day`. For port conflicts, stop the other instance. Never delete volumes, rotate keys or run migrations with the API role. Rebuild the dashboard if it is stale.

### C. The agent demo (Ubuntu or WSL2)

```bash
sudo bash scripts/linux/setup_env.sh      # once
sudo -E bash scripts/linux/demo_agent_execution.sh
```

This exercises the development bubblewrap path with a deterministic ToolGateway run. It is not Firecracker evidence and does not enable production execution.

### Not yet possible

- The self-hosted Compose profile has not been started with real containers, because Docker was unavailable in the test environment. Compose configuration was only syntax-checked.
- Real isolation needs an authorised KVM host. None is recorded.

## 12. Where it stands, and what is next

**Done and tested locally:**

- Sandboxed test runner with canary, teardown verification and signed receipts.
- Identity: sign-up, login, device flow, one-time refresh tokens with family revocation, project-bound sessions.
- The shared workspace: project to admission, with exact-commit admission, idempotent replay, immutable policy pinning and run history.
- The `/v2` dispatch and runner API, the agent contracts, the ToolGateway and the local admission agent.
- Reported tests at the Day 1 and Day 2 checkpoints include 262 backend, 52 focused PostgreSQL and 40 agent and tool tests, all passing.

**Open, in priority order:**

1. **Security (P0):** the API-key lookup setting that any database session can change, and six tables without row-level security (`oauth_tokens`, `org_data_keys`, `devices`, `device_codes`, `provisioned_keys`, `token_cutover`). A remediation contract is drafted.
2. **Auth consolidation:** the Go CLI still calls the legacy `/oauth/*` routes. Migrate it to `/v1/auth/*`, then retire the old routes only after an observation window and the support lifetime of released clients.
3. **Production defaults:** a mistyped environment variable currently falls back to development settings.
4. **Real isolation:** guest identity and an authenticated host-to-guest handshake do not exist yet, assignment signatures are not truly verified, and Gate B needs an authorised KVM host.
5. **Approval gates:** the M1 interface draft is unapproved, and ADR-0015 to ADR-0020 are still proposed.
6. **Evidence and review:** no evidence packet or independent review is recorded for the token-lifecycle work.
7. **Inference privacy:** the direct-inference default in the Python CLI.

**Timeline.** A five-day product sprint ran 13 to 17 December. A six-day closeout plan runs 14 to 19 December: three build days (agent-runtime foundation, the real verification execution path, product integration and packaging) and three verification days, ending with a release-candidate decision on 19 December. The target is a **controlled pilot candidate**, explicitly not production trust qualification. The latest commit I can see is the plan itself, so I cannot tell how far Days 3 to 6 got.

**Who does what.** Per the latest brief, Codex CLI is the sole production-code writer and GPT-6 is the independent reviewer. Older documents name different writers, so that statement should be made authoritative. Work happens under READY task contracts with a frozen base commit, a path allowlist, a reviewer and acceptance commands. Nothing is merged or deployed without owner authorisation.

## 13. Go-to-market and design assets

- A minimal marketing site is planned in Next.js with Three.js and Framer Motion, two pages only (landing and docs), black and lime, solid colours, no fake numbers.
- A 40-second product ad is planned in Remotion.
- A clickable UI prototype of all ten dashboard screens exists (mock data). It is a design reference, not the production dashboard. The production dashboard may only improve existing screens until the evidence workflow is stable. **[HEAD]** Any Agents content in prototypes must use the corrected catalogue in §8 — the four retired names (Test Runner, Security Prober, Isolation Canary, Receipt Signer) must not reappear.

## 14. Caveats on this document

- Originally written from reading the repository and project notes; nothing was run. The 21 December integration re-verified claims against the `c3c8441` tree and the committed evidence packets, and corrected the items marked **[HEAD]**. It likewise ran none of the product.
- Counts and statuses are as reported in the repo evidence at the time of each report.
- **[HEAD]** Status after Day 3 — specifically Days 4–6 of the closeout and any 19 December release-candidate decision — is not recorded in this repository at `c3c8441`. See §12.
