# Workflo: every workflow, agent flow and automation

Prepared 20 December 2026 from `sprint/five-day-product` at `8ff3f12`, the architecture documents and your project notes. I read the code and documents; I did not run them. Mermaid diagrams render on GitHub, so this file can go straight into `docs/`.

**Status legend**

- **BUILT**: code exists in the repo.
- **BUILT-DEV**: exists, but only the development profile (not strict isolation).
- **PARTIAL**: some steps exist; the gaps are named.
- **PLANNED**: in the architecture or contracts, not implemented.

**Scope rule:** the Workflo Trust MVP only. `frontend/`, `backend/` and the `action/` folder ("Cortex Autopilot Impact Gate", with its Slack notifier) belong to Cortex Autopilot and are listed once, in section 5, so nobody mistakes them for Workflo automations.

---

## 0. Index

| ID | Workflow | Status |
| --- | --- | --- |
| W1 | Sign-up, organisation and project bootstrap | BUILT |
| W2 | CLI device login | BUILT (Go CLI still on legacy routes) |
| W3 | Project configuration and policy pinning | BUILT |
| W4 | Run admission | BUILT (full 10-step sequence PARTIAL) |
| W5 | Run lifecycle states | PARTIAL |
| W6 | Runner protocol (`/v2`) | BUILT, interface unapproved |
| W7 | Development verification run | BUILT-DEV |
| W8 | Production run (Firecracker) | PLANNED |
| W9 | Evidence, receipt and offline verification | PARTIAL |
| W10 | Outcome reconciliation (execution, QA, trust) | PARTIAL |
| W11 | Voice QA assistant | BUILT (turn-based) |
| A1 | Agent execution protocol | PLANNED as a loop, BUILT as ToolGateway |
| A2 | Mission `admission_consistency_v1` | Day 3 target |
| A3 | ToolGateway decision path | BUILT, two defects open |
| A4 | Local-model stage (llama.cpp) | BUILT, acceptance not established |
| A5 | Model proposal to verified finding | PLANNED rule |
| A6 | Local admission agent | BUILT |
| C1 | CI automation map (19 GitHub workflow files [HEAD]) | BUILT |
| C2 | Workflo GitHub Action and GitLab template | BUILT |
| C3 | Release pipeline (npm) | BUILT |
| C4 | Scheduled jobs | BUILT |
| C5 | GitHub App and Checks | PLANNED |
| C6 | n8n and Zapier style recipes | Buildable on the existing API |
| T1 | Change to acceptance (engineering process) | BUILT as process |

### System map

```mermaid
flowchart LR
  Dev["Developer"] --> CLI["CLI (Python, Go)"]
  Dev --> Dash["Dashboard (Next.js)"]
  CI["GitHub Actions / GitLab CI"] --> CLI
  CLI --> CP["Control plane (FastAPI)"]
  Dash --> CP
  CP --> PG[("PostgreSQL: policies, runs, attempts, events, outbox")]
  CP --> RD[("Redis: shared quotas")]
  CP --> Runner["Runner (worker/)"]
  Runner --> Guest["Guest engine (worker-engine)"]
  Guest --> Evid["Evidence and receipt"]
  Evid --> CP
  Evid --> Verify["workflo verify (offline)"]
```

---

## 1. Core product workflows

### W1. Sign-up, organisation and project bootstrap (BUILT)

```mermaid
flowchart TD
  A["User submits sign-up"] --> B["Create user, organisation, membership"]
  B --> C["Create the user's own project"]
  C --> D["Envelope-encrypt secrets with the organisation key"]
  D --> E["Login: password checked, session created"]
  E --> F["Opaque cookie references an encrypted PostgreSQL session"]
  F --> G["Dashboard shows workspace and project"]
```

Notes: roles are Owner, Admin, Developer, Reviewer. Login quotas are shared through Redis. Production start-up guards refuse weak configuration.

### W2. CLI device login (BUILT; Go client migration pending)

```mermaid
sequenceDiagram
  participant CLI
  participant CP as Control plane
  participant Browser
  CLI->>CP: Request device code
  CP-->>CLI: device_code, user_code, interval
  CLI->>Browser: Show URL and user code
  Browser->>CP: Signed-in user approves the code
  loop every interval
    CLI->>CP: Poll with device_code
    CP-->>CLI: authorization_pending or slow_down
  end
  CP-->>CLI: Access token and one-time refresh token
  CLI->>CLI: Store refresh token in OS keyring
  CLI->>CP: Refresh when access token expires
  CP-->>CLI: Rotated refresh token
  Note over CP: Reusing a rotated token revokes the whole token family
```

The Go CLI still calls `/oauth/*`. Target is `/v1/auth/*` (contract CP001-B). Refresh must be single-flight across processes or two terminals will log the user out.

### W3. Project configuration and policy pinning (BUILT)

```mermaid
flowchart TD
  O["Owner or Admin opens Projects"] --> R["Configure repository, runner pool, image digest"]
  R --> P["Choose a named policy profile"]
  P --> V["Validate every component, recompute digest"]
  V --> S["Pin: immutable, digest-addressed policy"]
  S --> H["Policy appears in project history"]
  X["Developer"] -.->|"cannot pin"| S
```

Only Owner and Admin pin dispatch policies. A pinned policy is never edited; a change creates a new version.

### W4. Run admission (BUILT; the 10-step target is PARTIAL)

```mermaid
flowchart TD
  A["Developer submits repo, exact commit SHA, Idempotency-Key"] --> B["Authenticate, resolve organisation and project"]
  B --> C["Check role and project access"]
  C --> D["Validate repo URL and provider; require full commit SHA"]
  D --> E{"Same Idempotency-Key seen?"}
  E -->|"yes, same request"| F["Return original run"]
  E -->|"yes, different request"| G["Reject: conflict"]
  E -->|"no"| H["Resolve pinned policy, recompute digest"]
  H --> I["Enforce time, memory, CPU, disk, process, output, agent and model limits"]
  I --> J["One transaction: run, attempt, policy snapshot, outbox row"]
  J --> K["CREATED to ADMITTED"]
  K --> L["Queued: QA not evaluated, trust unverified"]
```

Any failed check rejects the run before provisioning. A queued run without execution evidence must show QA "not evaluated" and trust "unverified". The UI never infers why a run is queued.

### W5. Run lifecycle (PARTIAL: `/v1` statuses are a projection of this model)

```mermaid
stateDiagram-v2
  [*] --> CREATED
  CREATED --> ADMITTED
  CREATED --> REJECTED
  ADMITTED --> PROVISIONING
  PROVISIONING --> SOURCE_ACQUISITION
  SOURCE_ACQUISITION --> PREPARING
  PREPARING --> EXECUTING
  EXECUTING --> EVALUATING
  EVALUATING --> COLLECTING_EVIDENCE
  COLLECTING_EVIDENCE --> TEARDOWN
  TEARDOWN --> VERIFYING_TEARDOWN
  VERIFYING_TEARDOWN --> SIGNING
  SIGNING --> COMPLETED
  PROVISIONING --> INFRASTRUCTURE_FAILED
  EXECUTING --> EXECUTION_FAILED
  VERIFYING_TEARDOWN --> TEARDOWN_FAILED
  SIGNING --> ATTESTATION_FAILED
```

Cancellation is a request that goes through teardown; it never skips cleanup. A retry creates a new attempt and never reuses the old workspace, approval or signing material.

### W6. Runner protocol, `/v2` (BUILT; contract still "not approved")

```mermaid
sequenceDiagram
  participant Op as Operator
  participant CP as Control plane
  participant R as Runner
  participant G as Guest
  Op->>CP: Create enrolment registration
  R->>CP: Enrol with enrolment token
  CP-->>R: Runner identity
  loop claim loop
    R->>CP: Claim (signed Ed25519 token, replay-checked)
    CP-->>R: Assignment with lease, fencing and attempt identity
  end
  R->>G: Provision sandbox, deliver run capability
  loop while running
    R->>CP: Heartbeat (renews lease)
    G-->>R: Bounded events
    R->>CP: Append events
  end
  R->>CP: Register artifacts and digests
  R->>CP: Complete, or Fail with infrastructure reason
  R->>CP: Teardown evidence
  Note over CP: Cancel is an intent flag delivered on the next heartbeat
```

Also present in code: policy `PUT/GET`, runner drain, revoke and rotate. Missing against the draft: `/v2/me`, `/v2/projects`, receipt, evidence and capabilities endpoints.

### W7. Development verification run (BUILT-DEV)

```mermaid
flowchart TD
  A["workflo run-dev or run"] --> B["Validate URL scheme (https, git, ssh) and args"]
  B --> C["Mount size-limited tmpfs"]
  C --> D["Clone repo into tmpfs, no network in the container"]
  D --> E["Start container: no network, CPU and memory limits, read-only root, tmpfs at /workspace"]
  E --> F["Worker engine runs repo tests plus probe groups"]
  F --> G["Canary: outbound HTTPS must FAIL"]
  G --> H["Kill container, unmount tmpfs, verify both gone"]
  H --> I["Build and sign receipt (Ed25519)"]
  I --> J["Receipt marked non-microVM, trust = development_only"]
```

Flags: `--test` (surface), `--deep-test` and `--aggressive-test` (model-backed tiers), `--security` (always runs). Only one functional tier runs at a time. `--dry-run` validates the plan without starting a sandbox.

### W8. Production run, Firecracker (PLANNED; Gate B not passed)

```mermaid
flowchart TD
  A["Runner claims attempt, checks KVM and pinned versions"] --> B{"Eligible?"}
  B -->|"no"| C["Run stays pending or fails with infrastructure reason. No fallback to Docker"]
  B -->|"yes"| D["Host acquires source with a short-lived read-only credential"]
  D --> E["Content-addressed snapshot, digest recorded"]
  E --> F["Boot one Firecracker microVM per attempt via jailer, fresh disk"]
  F --> G["Authenticated host-guest handshake over vsock (DS-04-A, not built)"]
  G --> H["Guest runs fixed profile, read-only source mount"]
  H --> I["Host collects lifecycle evidence"]
  I --> J["Independent teardown verification: VERIFIED_CLEAN or failure"]
  J --> K["Evidence verifier then signer"]
```

The source credential stays on the host and never reaches the guest. Dependencies come from lockfiles, prefetched through a host-side registry proxy for the strict profile.

### W9. Evidence, receipt and offline verification (PARTIAL)

```mermaid
flowchart TD
  A["Tool records, probe results, test output"] --> B["Hash-chained evidence ledger"]
  H["Host-observed evidence: isolation, canary, teardown"] --> B
  B --> C["Evidence manifest: artifact digests, ledger root"]
  C --> D["Evidence verifier (host, deterministic)"]
  D -->|"valid"| E["Signer (isolated, signs only)"]
  D -->|"invalid"| F["No receipt; trust = rejected"]
  E --> G["Receipt v5 envelope"]
  G --> H2["workflo verify --receipt --pubkey --evidence"]
  H2 --> I["Exit 0 valid, exit 1 tampered"]
```

### W10. Outcome reconciliation (PARTIAL)

```mermaid
flowchart TD
  A["Control plane and runner protocol"] --> X["Execution state"]
  B["Deterministic QA reconciler over validated evidence"] --> Y["QA state"]
  C["Trusted evidence, teardown and signing authority"] --> Z["Trust state"]
  M["Mission supervisor"] --> W["Mission state"]
  X --> UI["Dashboard shows four separate badges"]
  Y --> UI
  Z --> UI
  W --> UI
```

Rules: tests pass in a development namespace gives execution completed, QA passed, trust development_only. Missing or invalid evidence gives QA inconclusive, never a pass. A completed mission never advances execution, QA or trust.

### W11. Voice QA assistant (BUILT, turn-based)

```mermaid
flowchart TD
  A["Typed command or microphone clip"] --> B["Speech-to-text via provider (Sarvam, Fish Audio or ElevenLabs)"]
  B --> C["Editable text field"]
  A --> C
  C --> D["POST /v1/voice/resolve: bounded command resolver"]
  D --> E{"Target details missing?"}
  E -->|"yes"| F["Ask a clarifying question"]
  F --> C
  E -->|"no"| G["Typed QA request preview"]
  G --> H["User confirms"]
  H --> I["POST /v1/runs (existing run API)"]
  I --> J["Poll GET /v1/runs/{id}"]
  J --> K["Result and receipt, optional text-to-speech"]
```

A partial transcript never starts a run. Provider keys are stored server-side with envelope encryption. Text input works without any speech provider but still needs an authenticated project key.

---

## 2. Agent workflows

### Agent catalogue

**Target architecture (WORKFLO_MVP_ARCHITECTURE_V1, section 8): one deterministic orchestrator plus bounded roles**

| Role | Type | Authority |
| --- | --- | --- |
| Run orchestrator | Deterministic service | Owns lifecycle |
| Repository analyzer | Deterministic, optional local model | Read-only |
| Test planner | Optional LLM | Proposes only |
| QA probe agent | Bounded guest agent | Acts only through the ToolGateway |
| Evaluation judge | Deterministic | Owns verification classification |
| Security policy gate | Deterministic | Owns capability authorisation |
| Patch proposer | Deferred | No apply authority |
| Evidence verifier | Deterministic host service | May authorise signing |
| Signer | Isolated host process | Signs only, cannot alter results |

**Closeout set (six-day plan, section 7): one governed runtime, one deterministic workflow**

| Component | Responsibility | Authority |
| --- | --- | --- |
| Mission Supervisor | Build and sequence the admitted mission | Owns task lifecycle, cannot exceed policy |
| Admission Inspector | Check run, attempt, policy and admission event consistency | Read-only |
| Source Ingestor | Acquire the exact revision through an approved adapter | Read-only source |
| Test Executor | Launch the fixed approved profile in the development runner | Declared profile only |
| QA Reconciler | Interpret structured reports, classify infrastructure issues | Deterministic, owns QA |
| Evidence Collector | Hash, classify, bind and persist outputs | Intake only |

The closeout components are the first build of the target roles: Supervisor and Inspector correspond to the orchestrator and security gate, Test Executor to the QA probe agent, QA Reconciler to the evaluation judge, Evidence Collector to the evidence verifier's intake. There is no model-driven agent in the closeout.

**Agent profile contract (`AgentProfileV1`):** profile id, version, role, runtime bundle digest, entrypoint, task types, input and output schema digests, tool ids, delegatable roles, optional model profile and artifact digests, budget, creator. Profiles live in an immutable, digest-addressed registry.

**Rules for every agent:** typed inputs and outputs; static tool registration; grants scoped to run, attempt and task and expiring; budgets clamp to the lowest of policy, mission, profile and task; unknown tools, paths, endpoints and roles denied; no agent can edit its own profile, policy, grant, budget, run state, QA result, trust state or receipt; no chain-of-thought stored; no parallel agents.

### A1. Agent execution protocol (target)

```mermaid
flowchart TD
  O["OBSERVE"] --> P["PLAN"]
  P --> PC["POLICY_CHECK"]
  PC -->|"allowed"| E["EXECUTE_TOOL"]
  PC -->|"denied"| D["Record denial, do not retry with weaker permissions"]
  E --> CO["COLLECT_OBSERVATION"]
  CO --> EV["EVALUATE"]
  EV --> R["REPORT"]
  D --> EV
  R -->|"budget left and plan not done"| O
```

Hard limits sit outside the prompt: iterations (12 steps per batch), calls, bytes, wall time, concurrency, model tokens. Repository files, test output, web pages and issue text are data, never instructions.

### A2. Mission `admission_consistency_v1` (Day 3 target)

```mermaid
flowchart TD
  A["Run is admitted"] --> B["Mission Supervisor compiles mission and deterministic plan"]
  B --> C["Resolve agent profile from the registry"]
  C --> D["Validate against run, commit, org, project, policy digest, attempt, tools, budgets"]
  D --> E["Issue short-lived least-privilege capability grant"]
  E --> F["Read the bounded admission projection through the ToolGateway"]
  F --> G["Check run, project, attempt, commit and policy binding"]
  G --> H["Recompute canonical policy and admission-event digests"]
  H --> I["Verify attempt binding"]
  I --> J["Confirm record claims no execution, QA success, trust or receipt"]
  J --> K["Typed bounded report plus evidence reference"]
  K --> L["Append-only activity events in PostgreSQL, shown in Runs detail"]
```

Outcome: mission completed, execution still queued, QA not evaluated, trust unverified.

### A3. ToolGateway decision path (BUILT, two defects open)

```mermaid
flowchart TD
  A["Tool request: http_get, http_post, read_log, list_files, read_file"] --> B["Schema and size validation of arguments"]
  B --> C{"Tool registered and granted?"}
  C -->|"no"| X["ToolDenied"]
  C -->|"yes"| D{"Allowlist: host ends .workflo.internal or path under /workspace, /workflo/artifacts"}
  D -->|"no"| X
  D -->|"yes"| E["Execute with bounds: 64 KB HTTP, 200 log lines or 16 KB, 500 files"]
  E --> F["Bound the result"]
  F --> G["Write JSONL record, allowed or denied"]
  X --> G
  G --> H["Host ingests into hash-chained ledger"]
  H --> I["Bound to the receipt through the evidence binding"]
```

Trust model: tool records are self-reported by the sandbox and notarised by the host. A compromised agent can omit its own records but cannot forge host-observed evidence, alter the ledger or sign a receipt. The network rules enforce the same host restriction at packet level.

**[HEAD] Both former Day 3 prerequisite defects are closed in `agent_tools.py`:** redirects are revalidated at every hop by `_SafeRedirectHandler` before the redirected request is sent, and `_read_file` rejects files above `MAX_HASH_FILE_BYTES` and hashes incrementally in bounded chunks in one pass (no whole-file reread). Day 3 acceptance required both closed; independent security review of the gateway boundary remains outstanding.

### A4. Local-model stage, llama.cpp (BUILT; real-model acceptance not established)

```mermaid
flowchart TD
  A["Deep or aggressive tier selected"] --> B["Verify SHA-256 of base GGUF, test-gen, reasoning, reporting adapters"]
  B -->|"drift or missing"| F["Fail closed"]
  B --> C["Verify digest-pinned llama.cpp image"]
  C --> D["Start llama-server bound to loopback"]
  D --> E["Discover exactly three adapters"]
  E --> G["Generate: test-gen proposes candidate tests"]
  G --> H["Parse and validate output"]
  H -->|"malformed"| F
  H --> I["Compile and policy-check"]
  I -->|"unsafe path or failure"| F
  I --> J["Execute in the guest"]
  J --> K["Reporting adapter summarises"]
  K --> L["Tear down process and ephemeral state"]
  L -->|"teardown failure"| F
```

Not Ollama or vLLM. Hosted source-bearing inference is out of scope until privacy enforcement is proven.

### A5. Model proposal to verified finding (rule)

```mermaid
flowchart TD
  A["Model proposes a test or finding"] --> B["Candidate only"]
  B --> C{"Compiles and passes policy checks?"}
  C -->|"no"| X["Discarded, recorded"]
  C -->|"yes"| D["Runs in the guest"]
  D --> E{"Reproducible evidence?"}
  E -->|"no"| Y["Inconclusive"]
  E -->|"yes"| F["Deterministic verification assigns verified_failure"]
```

A model can never create a verified failure; only the deterministic judge can.

### A6. Local admission agent (BUILT)

```mermaid
flowchart TD
  A["Export admission record from Runs"] --> B["scripts/local_admission_agent.py file.json"]
  B --> C["One fixed read through the worker ToolGateway"]
  C --> D["Recompute policy and admission digests"]
  D --> E{"Consistent?"}
  E -->|"yes"| F["Report consistent"]
  E -->|"no"| G["Reject (four inconsistent forms detected)"]
```

It uses no model and accepts no commands from the file. The export is unsigned, so someone who rewrites the whole record can recompute the digests. It proves consistency only, not that the commit exists or that anything ran.

---

## 3. Automations in the product repo

### C1. CI automation map (BUILT)

```mermaid
flowchart TD
  PR["Pull request or push"] --> CI["ci.yml: backend, contracts, workspace, ai-integration, nextjs, docker-build"]
  PR --> CPW["control-plane.yml: tests (path-filtered)"]
  PR --> DB["dashboard.yml: build"]
  PR --> CL["cli.yml, workflo-cli.yml: tests, dry-run matrix"]
  PR --> NC["native-cli.yml: Go CLI tests"]
  PR --> WK["worker.yml: test, docker (path-filtered)"]
  PR --> LG["linux-gate.yml: Linux sandbox gate"]
  PR --> SS["security-scan.yml: Python security"]
  PR --> TS["tenant-shield.yml (Workflo QA): action dry-run, fail-closed"]
  PR --> VA["validate.yml: architecture review"]
  Main["Push to main"] --> CD["cd.yml: build and push image"]
  Manual["Manual dispatch"] --> AD["agent-execution-demo.yml"]
  Manual --> G4["p4-gate4-real-artifacts.yml"]
  Manual --> G5["p4-model-acceptance.yml: protected acceptance, independent verification"]
```

| Workflow | Trigger | Jobs |
| --- | --- | --- |
| `ci.yml` | PR to main, develop, `p4/**`; push; manual | backend, contracts, workspace, ai-integration, nextjs, docker-build |
| `control-plane.yml` | push and PR on paths; manual | test |
| `dashboard.yml` | push and PR on paths | build |
| `cli.yml` | push and PR on paths | test |
| `workflo-cli.yml` | push and PR on paths | test, dry-run-matrix |
| `native-cli.yml` | push and PR on paths | test (Go CLI) |
| `worker.yml` | push and PR on `scripts/release/**` | test, docker |
| `linux-gate.yml` | push to main and `p4/**`; PR; manual | linux-sandbox-gate |
| `security-scan.yml` | push and PR to main; manual | python-security |
| `tenant-shield.yml` ("Workflo QA") | push and PR to main; **nightly 03:00 UTC**; manual | action-dry-run, action-fail-closed |
| `validate.yml` ("Architecture Review") | push and PR to main; manual | validate |
| `cd.yml` | push to main; manual | build-and-push |
| `agent-execution-demo.yml` | manual | demo |
| `p4-gate4-real-artifacts.yml` | manual with `release_commit` | gate4-real-artifacts |
| `p4-model-acceptance.yml` | manual with `release_commit` | protected-acceptance, independent-verification |
| `benchmark.yml` | **weekly, Sunday 03:00 UTC**; manual | benchmark |
| `workflo-npm.yml` | push and PR on paths; release | build-and-smoke, install-matrix, publish |

Purposes are taken from workflow and job names; I did not read every step. The p4 workflows share one concurrency group, so two real-model release runs cannot overlap. Several workflows state in a comment that they create no releases, comments or pushes.

### C2. Workflo GitHub Action and GitLab template (BUILT)

```mermaid
flowchart TD
  A["Workflow step: uses Workflo QA Tests"] --> B["Set up Python"]
  B --> C{"dry-run true?"}
  C -->|"yes"| D["Validate run plan, exit 0, no clone, no sandbox"]
  C -->|"no"| E["Run selected tiers: test, security"]
  E --> F["security tier needs start-command and port"]
  F --> G["Write results JSON or receipt to results-path"]
  D --> G
```

Inputs: `results-path`, `tiers`, `start-command`, `port`, `config-file`, `dry-run`, `python-version`, `install-playwright`. The GitLab template `ci-templates/gitlab.yml` defines a reusable `.workflo` job with `RESULTS_PATH`, `REPORT_FORMAT`, `PYTEST_ARGS` and `INSTALL_PLAYWRIGHT`. I read only its header, not the script.

### C3. Release pipeline (BUILT)

```mermaid
flowchart LR
  A["Change under packages/npm-workflo"] --> B["build-and-smoke"]
  B --> C["install-matrix"]
  Rel["GitHub release published"] --> P["publish"]
  C --> P
```

The npm package vendors wheels (including `cortex-auth`). Retiring `/oauth/*` must account for every released CLI that still calls it.

### C4. Scheduled jobs (BUILT)

- **Nightly 03:00 UTC:** `tenant-shield.yml` (Workflo QA: action dry run and fail-closed check).
- **Weekly, Sunday 03:00 UTC:** `benchmark.yml`.

### C5. GitHub App, webhooks and Checks (PLANNED, not in the MVP)

```mermaid
flowchart TD
  A["GitHub event: PR opened or pushed"] --> B["Webhook receiver"]
  B --> C["Verify signature, dedupe by delivery ID, replay controls"]
  C --> D["Match installation and repository allowlist"]
  D --> E["Admit run for the exact head SHA (idempotent)"]
  E --> F["Run completes"]
  F --> G["Create Check with annotations"]
```

The MVP deliberately avoids a public webhook endpoint: GitHub Actions is the entry point, and the Checks write API needs a GitHub App. Planned later: Slack and Teams outbound alerts (signed webhook), Jira and Linear linking, GitLab adapter, a scoped MCP connector after threat review, a thin VS Code extension.

### C6. n8n and Zapier style recipes (buildable on the existing API)

**Facts that shape these recipes**

- Workflo has **no outbound webhooks and no n8n or Zapier node** today. Everything below polls.
- Run creation: `POST /v1/runs` with `repo_url`, `probe_groups`, and optional `commit_sha`, `start_command`, `port` (the `RunRequest` schema). Status: `GET /v1/runs/{id}`. Also present: list, cancel, logs, `/proof`.
- Auth: an API key header (`X-Workflo-Key` or `X-API-Key`) or a Bearer token.
- Always send the exact commit SHA. Use the delivery or commit id as the idempotency key where the endpoint supports it (`/v2/runs` does; check the OpenAPI for `/v1`).
- Events replay, findings and receipt endpoints from the architecture document are not in the `/v1` code I read.
- Verify payloads against the live OpenAPI before building. I read route names and one schema, not full bodies.

**Recipe 1: verify every pull request, then report**

```mermaid
flowchart TD
  T["Trigger: GitHub pull_request opened or synchronize"] --> S["Set: repo_url, head commit SHA"]
  S --> H["HTTP Request: POST /v1/runs"]
  H --> W["Wait 30 seconds"]
  W --> G["HTTP Request: GET /v1/runs/{id}"]
  G --> I{"Terminal status?"}
  I -->|"no"| W
  I -->|"yes"| SW{"Execution, QA, trust"}
  SW -->|"QA passed, trust acceptable"| OK["GitHub: commit status success, Slack: green"]
  SW -->|"QA failed"| BAD["GitHub: commit status failure, Slack: link to run"]
  SW -->|"inconclusive or not verified"| WARN["Comment: needs review, never mark as pass"]
```

| Node | Type | Configuration |
| --- | --- | --- |
| Trigger | GitHub Trigger / Zapier "New Pull Request" | events: opened, synchronize |
| Set | Edit fields | `repo_url`, `commit_sha` = head SHA |
| Create run | HTTP Request | POST, API key header, JSON body |
| Poll | Wait + HTTP Request | loop until a terminal status, with a timeout |
| Branch | Switch / Paths | on the three outcome dimensions, never on one flag |
| Report | GitHub (commit status) / Slack | status text with the run link |

Use a commit status rather than the Checks API: Checks needs a GitHub App.

**Recipe 2: nightly verification of the default branch** Schedule (cron) → HTTP POST `/v1/runs` for the latest commit of each project → poll → on failure create a Jira or Linear issue and post to Slack. Skip creating duplicates by keying the issue on the commit SHA.

**Recipe 3: receipt gate before a deploy**

```mermaid
flowchart TD
  A["Deploy pipeline starts"] --> B["Fetch receipt and evidence bundle for the commit"]
  B --> C["Execute node: workflo verify --receipt --pubkey --evidence"]
  C --> D{"Exit code 0?"}
  D -->|"yes"| E["Continue deploy"]
  D -->|"no (1 = tampered)"| F["Stop, alert, open incident"]
```

The deploy decision depends on the offline verification result, not on trusting the API response.

**Recipe 4: voice or chat command to run** Any chat trigger → `POST /v1/voice/resolve` → show preview → human confirmation node → `POST /v1/runs`. Keep the confirmation: a transcript must never start a run by itself.

---

## 4. Testing and engineering workflows

### T1. Change to acceptance (BUILT as process)

```mermaid
flowchart TD
  A["Owner issues READY task contract: base SHA, path allowlist, reviewer, acceptance commands, budget"] --> B["Single production writer implements on its own branch"]
  B --> C["Local tests: unit, PostgreSQL integration, adversarial, browser"]
  C --> D["CI: component workflows"]
  D --> E["Evidence packet: commands, exits, counts, digests, no secrets"]
  E --> F["Independent reviewer evaluates the exact SHA"]
  F -->|"findings"| B
  F -->|"clean"| G["Owner accepts, status log updated"]
  G --> H["Merge and release only with explicit owner authorisation"]
```

Evidence classes keep claims honest: local integration, real PostgreSQL, real KVM. SQLite results must never be labelled PostgreSQL evidence, and development runs must never be labelled strict isolation.

### Test inventory (reported counts, at the time of each report)

| Area | What is covered | Reported |
| --- | --- | --- |
| Control plane | auth, workspaces, admission, dispatch, RLS, token lifecycle | 262 backend tests in the Day 1 run; 52 focused PostgreSQL tests on Day 2 |
| Token lifecycle on PostgreSQL | rotation, race and logout, boundaries, device race, invitation cancel, overlap, cross-tenant writes | 7 cases |
| Agent runtime and tools | ToolGateway, allowlists, adversarial inputs | 40 on Day 2 |
| Dashboard | preflight, lint, typecheck, build, browser journey | 13 preflight; 9 and 5 browser checkpoints |
| Launcher | start-up safeguards | 5 |
| Schema contracts | models, digests, DAG, plan validation | 312 reported earlier |
| CLI | Python and Go | Python 132 reported earlier; Go suites run in `native-cli.yml` |

Gates not yet passed: Gate B (real KVM), M1-01 to M1-15, container start-up of the Compose profile, real-model acceptance, independent reviews of CP001-A and the new security work.

### Six-day closeout test plan (17 to 19 December)

- **Day 4:** contracts, backend, tenancy and security verification.
- **Day 5:** full end-to-end, browser, reliability and product acceptance.
- **Day 6:** clean-room regression, installation, release-candidate decision.

---

## 5. Not Workflo (so it is not confused)

- `action/` ("Cortex Autopilot Impact Gate") posts a Slack summary on warn or block through an incoming webhook. It calls a Cortex server, not the Workflo control plane. `backend/` and `frontend/` are the same product.
- The Workflo MVP has no Slack, Teams, Jira or Linear integration.

---

## 6. Application work, excluding deployment (in priority order)

**Backend**

1. SEC-08 and the remaining row-level-security tables (contract `SEC04-08`).
2. Evidence and review packet for the token lifecycle (CP001-A).
3. Go CLI to `/v1/auth/*` (CP001-B), then retire `/oauth/*` after the window (CP001-C).
4. Production-mode defaults that fail closed (HARD-01).
5. Reconcile `/v2` with the M1 draft: build or drop `/v2/me`, `/v2/projects`, receipt, evidence and capabilities; decide on the extras.
6. Public run events replay, findings and receipt endpoints, policy validation and audit query (architecture section 12).

**Agent architecture** 7. ToolGateway fixes: redirect revalidation and bounded hashing. 8. Profile registry, capability grants, budgets and the deterministic Mission Supervisor. 9. Mission `admission_consistency_v1` with durable, append-only activity in `run_events`. 10. Source Ingestor, Test Executor profile, QA Reconciler, Evidence Collector. 11. DS-04-A guest identity and authenticated handshake, then DS-04-A2 assignment signature verification.

**Frontend (existing screens only)** 12. Runs detail: mission activity, four separate states, explicit missing-evidence and receipt-unavailable states.

**Testing** 13. Adversarial suites for every new boundary; PostgreSQL negative tests as the non-owner role with zero skips; a manifest test that fails when a table lacks a disposition; browser journey after each UI change.

**Blocked on things outside code:** Gate B (authorised KVM host), the M1 interface approval, ADR-0015 to ADR-0020 ratification, and the Docker-capable environment for the Compose test.

## 7. What I could not confirm

- Steps inside most GitHub workflows, the GitLab script, and the root Action beyond its inputs.
- Request and response bodies for `/v1` and `/v2` (only route names and the `RunRequest` fields).
- What Days 4 to 6 of the closeout delivered and whether a release-candidate decision was taken. **[HEAD]** Day 3 *is* now evidenced in this tree (`SPRINT-DAY-3`, 14 December); Days 4–6 and any RC decision remain unrecorded at `c3c8441`.
- Whether the DataHub package is in MVP scope.