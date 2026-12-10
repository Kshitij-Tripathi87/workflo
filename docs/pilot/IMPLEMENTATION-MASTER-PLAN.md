# Workflo — Consolidated Implementation Master Plan

**Document type:** Single end-to-end implementation plan (planning → deployment → operation)  
**Baseline inspected:** GitHub `main` at `639199678e403bde7e3060efcb563c3113f4e160` (30 November 2026)  
**Status:** APPROVED for execution by the product owner on 30 November 2026 (checkpoint C0, PILOT-007). Approval covers sequencing and staffing; it does not ratify any ADR, change any API contract, or claim that any capability works.  
**Consolidates:** `docs/agent-workspace/*`, `docs/pilot/DECISIONS-AND-STATUS.md`, `docs/adr/*`, `docs/blueprint/*`, `docs/architecture/*`, `docs/implementation/*`, `docs/reconciliation/*`, `docs/release/*`, `docs/workflo/*` (see §17 traceability).

---

## 0. How to use this plan

1. This is the one execution plan. Older plans remain for traceability only; where they disagree with this plan, follow the precedence in §0.2.
2. Work is organized into **16 phases (P0–P15)** that follow the software development life cycle: governance, verification of what exists, requirements, design, foundation, implementation, integration, hardening, release, deployment, operation and expansion.
3. Every phase has: goal, entry criteria, work packages (IDs), deliverables, tests, exit gate and evidence class.
4. Every work package becomes one task contract (§5.3) with one implementation owner, an immutable base SHA and a path allowlist.
5. Nothing is "done" without recorded evidence (§9.4). A model-generated claim is not evidence.

### 0.1 Status vocabulary

| Status | Meaning |
|---|---|
| NOT_STARTED | No work |
| IN_PROGRESS | Being implemented |
| IMPLEMENTED_UNVERIFIED | Code exists; no accepted test evidence |
| MOCK_TESTED | Passes with fakes/mocks only |
| LOCAL_INTEGRATION_TESTED | Real local services, no real KVM boundary |
| REAL_KVM_TESTED | Ran on a real Firecracker/KVM host |
| OFFLINE_VERIFIED | Verified on a separate clean process/machine with networking disabled |
| ACCEPTED | Owner accepted the evidence |
| BLOCKED | Named dependency missing (hardware, decision, credential) |
| NOT_IMPLEMENTED | Deliberately absent |

Never promote a lower class to a higher class by wording. A skipped test is NOT_PROVEN, never passed.

### 0.2 Authority and precedence

1. Human product owner (scope, budget, ratification, credentials, acceptance).
2. Accepted ADRs: ADR-0001, ADR-0022 (Firecracker/KVM only, no fallback), ADR-0024 (Go CLI, incremental Go runner).
3. `PRODUCT_BOUNDARIES.md`, `SECURITY.md`, `docs/security-invariants.md` (where consistent with ADR-0022).
4. **This plan** (sequencing, staffing, phases) together with `docs/agent-workspace/WORKFLO-PILOT-MASTER-CONTEXT.md`.
5. Canonical schemas (`packages/workflo-schema`) and approved versioned contracts.
6. Detailed specs: CLI spec, M1 API freeze, quality gates, Gate B plan.
7. Current source code and tests (truth about what exists).
8. Historical blueprints, workplans, audits (background only).

---

## 1. End goal

### 1.1 Product end goal

Workflo is the **independent execution-evidence layer for software changes, including AI-assisted changes**. For an exact source revision and an explicit policy it:

1. executes approved checks inside a fresh, verified Firecracker/KVM microVM on customer-controlled infrastructure;
2. captures bounded, attempt-scoped evidence;
3. independently verifies host-side teardown;
4. signs a receipt only after trusted validation;
5. lets anyone verify that receipt offline without trusting Workflo's servers.

Every run reports three independent outcomes — **Execution**, **QA**, **Trust** — and never claims the software is defect-free.

### 1.2 Milestone end goals

| Milestone | End state | Phases |
|---|---|---|
| **M0 — Verified baseline** | Every existing component has a recorded disposition and test evidence; CI is honest | P0–P3 |
| **M1 — Pilot proof** | Native Go CLI → `/v2` admission → enrolled runner → real Firecracker microVM → pinned pytest → evidence → independent teardown → signed receipt → offline verification, on real KVM, accepted by owner | P4–P10 |
| **M2 — Pilot deployment** | Hardened, packaged, deployed to an owner/customer KVM host; first design-partner pilot running with runbooks and monitoring | P11–P14 |
| **M3 — Beta** | GitHub private repos + PR checks, four language profiles, teams/RBAC, dashboard on real APIs, Go runner parity, optional BYOK metadata-only AI | P15 |

### 1.3 Definition of done for M1/M2

All 20 pilot acceptance criteria in `WORKFLO-PILOT-MASTER-CONTEXT.md` §18 pass, plus: clean install on the supported client target, deployment runbook exercised, backup/restore drill passed, monitoring live, no unresolved critical/high finding, owner acceptance recorded.

---

## 2. Verified current state (baseline)

Source-inspected on `main@6391996`. Test counts come from `docs/pilot/DECISIONS-AND-STATUS.md` (local runs, not re-executed for this plan). Re-verify everything in P1.

### 2.1 What exists

| Area | Path | What is there | Evidence class today |
|---|---|---|---|
| Native Go CLI | `apps/workflo-cli-go/` | `--help`, `--version`, `doctor` (client/runner `NOT_ASSESSED`), offline `run --dry-run --test` preview, `doctor --control-plane` health probe; `internal/cli`, `internal/controlplane`; CI `native-cli.yml` | MOCK / LOCAL_INTEGRATION (health only) |
| Python CLI | `apps/workflo-cli/` (1.1.1) | init, doctor, run, run-dev, status, verify, inspect, explain, keygen, config, auth; `exit_codes.py`; `llm_config.py` default `mode="direct"` | LOCAL (148 tests reported) |
| Control plane | `apps/control-plane/` | FastAPI routers: health, runs, keys, artifacts, audit, orgs, auth, key provisioning, inference, voice, OAuth; `services/dispatch_service.py` (Run+Attempt+Outbox atomic, leases); `core/startup_guards.py`; `db/rls/001_tenant_rls.sql` | LOCAL (185 passed; RLS not exercised) |
| Firecracker host | `worker/src/workflo_worker_host/` | admission, assignment (V1 + agentic V2), firecracker_client, manager (typed ops, no `execute_command`), network (nftables ruleset, injected applier), protocol, vsock_channel, guest_supervisor, guest_runtime, workload, slice | MOCK (143 passed, 3 KVM skips) |
| Guest engine | `apps/worker-engine/` | executor, agent_runner, agent_tools (ToolGateway), browser/grid adapters, web probes, security stage, model runtime (llama.cpp; `cloud_llm.py` direct client present) | LOCAL (204 reported) |
| Contracts | `packages/workflo-schema/` | `contracts/`: canonical, lifecycle, outcomes, runspec, policy, events, findings, evidence, receipt (v5 DSSE), patch, agentic; 24 JSON Schema exports | LOCAL (312 reported) |
| Dev receipts | `packages/sandbox-isolation/` | v5 dev writer/verifier (`file-dev` signer, namespace teardown record) | LOCAL, dev-only |
| Dev runtimes | `apps/sandbox-executor`, `packages/sandbox-runtime`, `supervisor/` | Docker / bwrap / namespaces | Dev/CI only (ADR-0022) |
| TS rebuild | `packages/contracts`, `db`, `events`, `sandbox`, `ingestor`, `executor` | Zod mirror, SQL/RLS/ledger, bwrap primitives | Frozen except mirror + SQL reference |
| Dashboard | `apps/dashboard/` | Next.js shell, Voice QA component | Shell only |
| npm wrapper | `packages/npm-workflo/` | Creates Python venv, installs wheels | To be replaced by native binaries |
| Scripts | `scripts/` | bootstrap/check/baseline, `linux/setup_env.sh`, `golden_run.sh`, `provision_firecracker.sh`, `build_runtime_image.sh`, `package_receipt_key.sh`, `release/*` P4 verifiers, worktree bootstrap | Mixed; audit in P1 |
| CI | `.github/workflows/` (17) | ci, cli, workflo-cli, native-cli, control-plane, worker, dashboard, linux-gate, validate, security-scan, p4-gate4, p4-model-acceptance, workflo-npm, cd, benchmark, tenant-shield, agent-execution-demo | `continue-on-error` at `tenant-shield.yml:86`, `validate.yml:60` — audit |

### 2.2 Confirmed gaps (source-level)

| Gap | Evidence |
|---|---|
| V1 runs accept only API keys | `apps/control-plane/app/api/v1/runs.py:80,198` `Depends(require_api_key)` |
| Dispatcher calls Docker dev executor, not Firecracker | `apps/control-plane/app/services/dispatch_service.py:475-477` `SandboxExecutor()` |
| No runner/worker API router | 11 `include_router` calls in `app/main.py`; none for runners |
| Commit identity too permissive | `packages/workflo-schema/.../contracts/runspec.py:54` `^[0-9a-f]{7,64}$` |
| No real cgroup/netns enforcement | `worker/.../manager.py:288-293`: jailer without `--cgroup`/`--netns`; probes check absence |
| Legacy receipt version still current for main flows | `workflo_schema/sandbox.py:33` `CURRENT_RECEIPT_VERSION = 4` |
| Direct (non-gateway) inference default | `apps/workflo-cli/src/workflo_cli/llm_config.py:48` |
| Assignment signatures not verifiable | PILOT-006: strict mode rejects all signatures (no trusted verifier) |
| Artifact pinning is path-based | PILOT-006: not cryptographic binary/image verification |
| No organization membership model | single `org_id`/`project_id` on `User`; `orgs.py` = export/delete only |
| No trusted signer or trust-anchor distribution | Only `file-dev` signer exists |
| No real KVM evidence anywhere | KVM tests skip; no host in recorded environments |
| Real-PostgreSQL RLS test never runs in CI and fails when run | Baseline BL-01/BL-02/BL-03 (`docs/pilot/baseline/RLS-VALIDATION.md`) |
| OAuth refresh is O(N×PBKDF2) over all tokens (DoS) | Baseline SEC-01 (`docs/pilot/baseline/SECURITY-SPOT-CHECK.md`) |
| Governance conflict — **resolved by PILOT-007** | Runbooks named Sonnet, master context any one agent, a local uncommitted AGENTS.md DeepSeek; now aligned on the Codex CLI agent with ChatGPT (GPT-6) review-only |

---

## 3. Target architecture

### 3.1 Planes and components

```text
 ┌──────────────────────── CLIENT PLANE (Linux / macOS / Windows) ───────────────────────┐
 │  workflo (Go, CGO-free)                                                              │
 │  auth · project · run · status · cancel · logs · evidence · verify --offline · doctor │
 │  OS credential store · JSON output · stable exit codes · never executes repo code   │
 └───────────────────────────────┬──────────────────────────────────────────────────────┘
                                 │ HTTPS (user bearer, Idempotency-Key)
 ┌───────────────────────────────▼──────── CONTROL PLANE (FastAPI, self-hosted) ───────┐
 │  /v1 (frozen, API key)        /v2 users: runs, me, projects, cancel, receipt         │
 │  OAuth device flow · project scope · policy/profile registry · admission            │
 │  PostgreSQL (RLS FORCE, non-owner role) · Run/Attempt/DispatchOutbox · audit        │
 │  /v2 runners: enroll · me · claims · heartbeat · events · complete · fail · drain   │
 │  Assignment signer (key separate from receipt signer) · receipt/evidence store       │
 └───────────────────────────────▲──────────────────────────────────────────────────────┘
                                 │ outbound-only, enrolled runner credential
 ┌───────────────────────────────┴──── CUSTOMER RUNNER (Linux x86_64 + KVM) ───────────┐
 │  Runner agent (Python worker/ for pilot; Go later)                                   │
 │  claim/lease/fencing · capacity · source broker (GitHub token host-side only)        │
 │  source inventory + digest → immutable block artifact                                │
 │  SandboxManager: admission → network apply → scratch disk → jailer + firecracker     │
 │  vsock protocol · host lifecycle evidence · 8 teardown probes · quarantine          │
 │  Trusted verifier → receipt signer (isolated process or KMS/HSM)                    │
 └───────────────────────────────┬──────────────────────────────────────────────────────┘
                                 │ typed vsock only
 ┌───────────────────────────────▼──────────── GUEST (fresh microVM per attempt) ──────┐
 │  guest init/supervisor · worker-engine pytest profile · bounded output/report       │
 │  no host mount · no Docker socket · no credentials · default-deny egress           │
 └──────────────────────────────────────────────────────────────────────────────────────┘
 Offline verifier: receipt + evidence bundle + trust key → verdict (no network)
```

### 3.2 Technology decisions

| Layer | Technology | Source |
|---|---|---|
| CLI | Go, `CGO_ENABLED=0`, single binary | ADR-0024 |
| Control plane | Python 3.11+, FastAPI, SQLAlchemy, PostgreSQL | ADR-0001 (brief ADR-014), ADR-0024 |
| Runner (pilot) | Existing Python `worker/` | ADR-0024 §2; master context §4.2 |
| Runner (post-pilot) | Go `apps/workflo-runner-go/`, only after parity + Gate B | ADR-0024 |
| Isolation | Firecracker + jailer + KVM, pinned digests | ADR-0022 |
| Guest | Pinned kernel/rootfs, Python + pytest profile | M1 spec |
| Contracts | Pydantic v2 authored → JSON Schema → Go/TS validated mirrors | ADR-0015 (proposed) |
| Hashing | RFC 8785 subset, no floats, `sha256:` digests, chain v2 | ADR-0016 (proposed) |
| Receipt | v5 DSSE envelope, Ed25519, validation-before-signing | ADR-0018 (proposed) |
| Dashboard | Next.js `apps/dashboard`, after M1 | ADR-0024 §10 |

### 3.3 Trust boundaries

| Boundary | Rule |
|---|---|
| Client ↔ control plane | User principal only; server derives scope; client-supplied org/project IDs are never proof of authority |
| Control plane ↔ runner | Separate runner principal; signed, expiring, attempt-bound assignments; fencing tokens |
| Runner host ↔ guest | Typed vsock; nonce, sequence, size caps; guest messages are observations, never authority |
| Runner ↔ GitHub | Short-lived repo-scoped token, host-side only, removed before guest start |
| Evidence ↔ signer | Signer outside guest and ordinary workload process; signs only validated payloads |
| Workflo ↔ model providers | No hosted inference in pilot; later BYOK metadata-only with consent |

### 3.4 Lifecycle and outcomes (pending ADR-0017 ratification)

`CREATED → ADMITTED → PROVISIONING → SOURCE_ACQUISITION → PREPARING → EXECUTING → EVALUATING → COLLECTING_EVIDENCE → TEARDOWN → VERIFYING_TEARDOWN → SIGNING → COMPLETED`. Failure terminals: `REJECTED`, `INFRASTRUCTURE_FAILED`, `EXECUTION_FAILED`, `TEARDOWN_FAILED`, `ATTESTATION_FAILED`. `CANCEL_REQUESTED` always proceeds through `TEARDOWN`. Outcomes: execution / QA (`pass|fail|warn|inconclusive|not_applicable`) / trust (`verified_clean|verification_failed|cleanup_incomplete|unknown`).

### 3.5 Target repository layout (create only when a task needs it)

```text
apps/workflo-cli-go/           canonical native CLI (exists)
apps/workflo-cli/              Python CLI — reference until parity, then deprecate
apps/control-plane/            FastAPI — extend additively (/v2)
worker/                        Python Firecracker host — pilot runner
apps/workflo-runner-go/        post-pilot Go runner (P15)
apps/worker-engine/            guest engine
packages/workflo-schema/       canonical contracts
packages/workflo-protocol-go/  generated/validated Go bindings
packages/npm-workflo/          native-binary shim (P12)
tests/e2e/ tests/contracts/ tests/security/ tests/verification/<reviewer>/
deploy/pilot/                  control-plane + Postgres self-host bundle (P13)
```

No source directory is moved, renamed or deleted without a migration manifest, dependency/CI impact analysis and owner approval.

---

## 4. Non-negotiable engineering rules

1. Firecracker/KVM is the only strict production boundary. No Docker/bwrap/namespace/WSL fallback; dev results are labelled non-microVM.
2. Missing KVM, artifacts or controls → runner ineligible; the run stays queued or fails explicitly.
3. `/v1` behavior and receipt v1–v4 verification stay compatible; new semantics are versioned.
4. One canonical contract authority; Go/TS types are generated or parity-tested.
5. No secrets, customer source or signing keys in model context, logs, RunSpec, events, receipts or guest.
6. No mandatory security/release gate is skipped, softened or marked `continue-on-error`.
7. The implementer never approves its own security, crypto, tenancy, KVM or release claim.
8. Every increment compiles, runs focused tests and keeps the integration branch runnable.
9. No merge to main, release or deployment without explicit owner instruction.

---

## 5. Operating model

### 5.1 Roles

| Role | Responsibility |
|---|---|
| Product owner (human) | Decisions D-01…D-14, credentials, KVM host, ratification, acceptance |
| Implementation agent (exactly one active) | All production code within a READY task contract |
| Independent reviewer(s) | Test-only writes under `tests/verification/<reviewer>/`; review high-risk diffs |
| Human security reviewer | Signing, tenancy, source custody, network isolation, real KVM acceptance |

### 5.2 Workflow per change

Inspect → failing test → smallest change → format/lint/type → unit → affected integration/contract → negative/security tests → diff review → record evidence class → fix before next slice. After two bounded attempts on an unexplained failure, stop and write a diagnostic note.

### 5.3 Task contract template

```text
Task ID / Phase:            Objective:
Base SHA:                   Implementation owner:      Reviewer:
Allowed paths:              No-touch paths:
Contract/ADR version:       Dependencies:
Acceptance commands:        Expected evidence class:
Stop conditions:            Rollback point:            Budget reservation:
Result: SHA / changed files / commands / pass-fail-skip / artifacts + digests / gaps
```

### 5.4 Branching

One branch per task from an immutable base (`impl/<task-id>`); reviewers branch from the exact tested SHA (`vv/<reviewer>/<task-id>`). The integrator merges one PR at a time and reruns affected gates.

### 5.5 Budget

Model/API ceiling $7.50 (working $6.75, reserve $0.75), metered per call in `docs/agent-workspace/model-calibration-results.md`. Infrastructure is excluded; no Workflo-funded fleet. If a call cannot be metered, it is not made.

---

## 6. Owner decision register

| ID | Decision | Needed before | Recommended default |
|---|---|---|---|
| D-01 | Name the single active implementation agent; reconcile AGENTS.md, runbooks and master context | P0 exit | **DECIDED (PILOT-007):** Codex CLI agent implements; ChatGPT (GPT-6) reviews only |
| D-02 | Ratify ADR-0015 (contract authority) | P2 | Ratify |
| D-03 | Ratify ADR-0016 (canonical JSON, chain v2) | P2 | Ratify |
| D-04 | Ratify ADR-0017 (lifecycle); decide pre-provisioning cancellation edge | P2 | Ratify; add explicit pre-provisioning cancel edge by amendment |
| D-05 | Ratify ADR-0018 (receipt v5, signer isolation) | P2 | Ratify |
| D-06 | Ratify ADR-0019 minimal policy bundle for pilot | P2 | Ratify with pilot profile |
| D-07 | Ratify ADR-0020 event/evidence fields | P2 | Ratify |
| D-08 | Approve M1 `/v2` user + runner API and error envelope | P2 exit | Approve |
| D-09 | Approve CLI command/flag/JSON/exit-code contract | P2 exit | Approve |
| D-10 | Provide authorized Linux x86_64 KVM host + pinned Firecracker/jailer/kernel/rootfs sources | P8 entry (start securing in P1) | **TRACKED:** requirements in `docs/pilot/KVM-TEST-HOST-REQUIREMENTS.md`; M1 blocked until available. Nested WSL2 virtualization not approved |
| D-11 | Signing design (KMS/HSM vs isolated signer process) and trust-anchor distribution | P9 entry | Isolated signer process with exported public key for pilot |
| D-12 | Pilot tenancy: single personal workspace/project | P5 | Yes for M1; membership in P15 |
| D-13 | Pilot deployment target and design partner | P13 entry | Owner host first, then one partner |
| D-14 | Disposition of Cortex/legacy docs and surfaces | P3 | Label as non-Workflo; no deletion |

ADR-0021 (patch) and ADR-0023 (agent runtime) stay Proposed until P15.

---

## 7. Phases

Sizing: S (≤2 days), M (3–5 days), L (1–2 weeks), XL (2+ weeks) for one implementer. There is no fixed release date; gates decide.

### P0 — Governance and programme setup (S)

**Goal:** one operating model, one plan, decisions scheduled. **Entry:** this plan drafted.

| WP | Work |
|---|---|
| P0.1 | Owner approves this plan; record in `docs/pilot/DECISIONS-AND-STATUS.md` |
| P0.2 | Resolve D-01; update AGENTS.md (outside the Turborepo-managed block), `docs/agent-workspace/README.md` and runbook headers to match |
| P0.3 | Freeze integration base SHA; create tracker (one issue per WP) |
| P0.4 | Set up budget ledger and spend caps; verify metering |
| P0.5 | Schedule D-02…D-14 against phase entries |

**Exit:** plan approved, D-01 recorded, tracker exists. **Evidence:** decision record.

### P1 — Verify and validate the existing system (L)

**Goal:** independently re-establish what actually works and assign every component a disposition (§8). **Entry:** P0 exit.

| WP | Work | Output |
|---|---|---|
| P1.1 | Environment record: OS, Python, Go (pinned, provenance-verified), Node/pnpm, KVM presence, Postgres | `docs/pilot/baseline/ENVIRONMENT.md` |
| P1.2 | Run every suite exactly as CI does: schema export check + tests, Python CLI, control plane, worker, worker-engine, sandbox-runtime smoke, Go CLI (`-race`, vet, gofmt), dashboard lint/build, TS contracts/events | Per-suite pass/fail/skip counts, durations, exit codes |
| P1.3 | Workflow audit: trigger, commands, skips, `continue-on-error`, unpinned actions, secrets, Workflo vs Cortex scope, for all 17 workflows | `docs/pilot/baseline/CI-AUDIT.md` |
| P1.4 | Script audit: inspect/run every script in `scripts/` and root installers (§8.3) | `docs/pilot/baseline/SCRIPT-AUDIT.md` |
| P1.5 | Contract audit: Python models vs JSON Schema exports vs TS mirror; V1 vs proposed V2 fields | Contract gap list |
| P1.6 | Security spot audit: OAuth token sealing (`api/oauth.py` vs `api/v1/auth.py`), startup guards, RLS SQL, direct inference paths, credential storage, voice provider keys | Severity-ranked findings |
| P1.7 | Real PostgreSQL RLS test (`tests/test_postgres_rls_integration.py`) with non-owner, no-BYPASSRLS role | Pass/fail evidence |
| P1.8 | Worker V&V: fake-client suites; read manager/admission/network/protocol for fail-closed behavior; KVM tests recorded BLOCKED if no host | Worker findings |
| P1.9 | Dev golden runs (`scripts/linux/setup_env.sh`, `golden_run.sh`) on a Linux dev host, labelled DEV_ONLY | Receipt + verify output |
| P1.10 | Publish component disposition matrix with evidence links | `docs/pilot/baseline/DISPOSITION.md` |

**Exit:** every component has KEEP / HARDEN / REWRITE / NEW / FREEZE / RETIRE with evidence; false-greens listed.

### P2 — Requirements and contract freeze (M)

**Goal:** settle only the interfaces needed for M1; nothing consumes a guessed field. **Entry:** P1.5 complete; D-02…D-07 scheduled.

| WP | Work |
|---|---|
| P2.1 | Owner ratifies ADR-0015…0020 (disposition recorded in each ADR) |
| P2.2 | SourceSpec/RunSpec V2: exact 40-hex SHA-1 object ID (explicit hash-algorithm field reserved), repository identity, snapshot digest; V1 unchanged |
| P2.3 | `/v2` user API: `POST /v2/runs`, `GET /v2/runs/{id}`, `POST /v2/runs/{id}/cancel`, `GET /v2/me`, `GET /v2/projects`, `GET /v2/runs/{id}/receipt`, evidence metadata |
| P2.4 | Runner protocol V1: enroll, me, claims, heartbeat (fencing token + sequence), events, complete, fail, drain, revoke |
| P2.5 | Error envelope and error-code registry (M1 freeze §5) |
| P2.6 | Signed assignment binding for M1 (policy, image digests, limits, network, expiry, nonce) |
| P2.7 | Host/guest message registry freeze (existing 7-type protocol plus additions) |
| P2.8 | CLI contract: commands, flags, JSON schemas, numeric exit codes (start from `workflo_cli/exit_codes.py`) |
| P2.9 | Pilot profile `python-pytest@<version>`: image digest, argv, env allowlist, limits, report schema, exit mapping |
| P2.10 | Pilot policy bundle (12 components per ADR-0019) |
| P2.11 | Golden fixtures: API requests/responses, receipts (v1–v4 + v5), evidence manifests; V1 OpenAPI snapshot |
| P2.12 | Requirements traceability: M1-01…M1-15 and pilot criteria 1–20 mapped to tests |

**Exit:** D-08/D-09 approved; fixtures committed; schema export check green.

### P3 — Engineering foundation, CI and script rewrite (M)

**Goal:** trustworthy build/test pipeline and clean tooling before feature work. **Entry:** P1.3/P1.4 complete (can run in parallel with P2).

| WP | Work |
|---|---|
| P3.1 | Toolchain pins: Go via `go.mod` toolchain + checksum-verified official download; Python locked requirements with hashes; pnpm frozen lockfile |
| P3.2 | Rewrite `scripts/bootstrap.sh`, `check.sh`, `baseline.sh` behind one documented `make` surface: `bootstrap`, `test-<suite>`, `baseline`, `e2e-dev`, `gate-b` (reports BLOCKED without KVM) |
| P3.3 | CI restructure: required path-filtered checks; remove or justify every `continue-on-error` (report steps may continue, the final gate must fail); pin third-party actions by SHA |
| P3.4 | Contract parity jobs: Python → JSON Schema → TS and → Go |
| P3.5 | PostgreSQL service in control-plane CI; RLS test non-skipping |
| P3.6 | Secret scanning, pip-audit, govulncheck, pnpm audit, SBOM job |
| P3.7 | Protected self-hosted KVM job definition (`gate-b.yml`), disabled until D-10 |
| P3.8 | Docs hygiene: banner Cortex docs (`docs/api.md`, install, setup, tutorial, connectors, policy, benchmark, demo scripts, business, blog) and superseded docs (`locked-manifests.md`, `architecture.md`, blueprint); fix master-context reference to `docs/api.md`; refresh or mark `blueprint/MANIFEST.json` historical |

**Exit:** all required checks real and green on base; no silent false-greens. **Evidence:** CI run URLs.

PILOT-011 clarification: P3.5 must expose the known BL-02 failure without
suppression. Its CI infrastructure may be implemented before P5.7, but P3's
overall green exit remains blocked until the separately authorized P5.7 repair
passes. P3 does not include that production repair.

### P4 — Native Go CLI (L)

**Goal:** a usable `workflo` binary for the M1 path, no Python/Node runtime. **Entry:** P2.8 approved.

| WP | Work |
|---|---|
| P4.1 | Internal restructure (same module): `internal/app`, `commands`, `config`, `output`, `api`, `auth`, `source`, `verify` |
| P4.2 | Versioned config, explicit unknown-field rule, documented migration from Python CLI config |
| P4.3 | Human + `--json` output with golden tests; stable exit codes from P2.8 |
| P4.4 | Typed API client: timeouts, cancellation, request/correlation IDs, Idempotency-Key, Retry-After, error-envelope decoding, mandatory TLS |
| P4.5 | Generated/validated protocol types with parity test against JSON Schema |
| P4.6 | `doctor`: client checks + runner checks (`/dev/kvm`, Firecracker/jailer digests, cgroups v2, nft, vsock) → `CLIENT_READY`, `RUNNER_STRICT_ELIGIBLE`, `RUNNER_DEV_ONLY`, `RUNNER_INELIGIBLE`; eligibility only from tested evidence |
| P4.7 | `init`: metadata-only detection; never executes repo code |
| P4.8 | Source resolution: GitHub HTTPS URL + ref → full SHA without executing repo content; displayed before submit |
| P4.9 | `run`, `status`, `cancel`, `logs` (bounded), `evidence download` against `/v2` |
| P4.10 | `verify --offline`: v5 DSSE + v1–v4 compatibility, parity-tested against the Python verifier on golden receipts |
| P4.11 | Cross-builds linux/amd64, darwin/arm64+amd64, windows/amd64; inspect produced binaries |

**Tests:** unit, golden transcripts, fuzzing (args, URL/SHA), HTTP fault injection, redaction canaries, Python-vs-Go parity fixtures. **Exit:** binary runs without Python; CLI contract tests pass. **Evidence:** LOCAL_INTEGRATION.

### P5 — Authentication, identity and tenancy (M)

**Goal:** CLI user authenticates safely; server enforces project scope. **Entry:** P4.4, D-12. **Tier 3 (owner approval + human review).**

| WP | Work |
|---|---|
| P5.1 | Implement the shared OAuth token service and storage; seal new verifiers, add indexed access/refresh lookup, and cut over by refresh-only revocation of all pre-cutover refresh credentials (reauthentication required). Preserve existing access-token expiry/revocation behavior. Keep `/oauth/*` live as a compatibility surface delegating to the same service as canonical `/v1/auth/*`; do not retire it. See `docs/pilot/contracts/CP001-A-READY-CONTRACT.md` |
| P5.2 | Go device flow: browser/no-browser, polling interval/expiry, pending/denied/expired |
| P5.3 | Atomic one-time refresh rotation, replay rejection with family-wide revocation, concurrency/failure-atomicity tests, atomic device-code exchange, and cross-prefix logout/revoke consistency. See CP001-A acceptance matrix |
| P5.4 | Credential store: macOS Keychain, Windows Credential Manager, Secret Service; disclosed atomic 0600 file fallback |
| P5.5 | Control-plane principal abstraction: user, API key, runner, GitHub installation — not interchangeable |
| P5.6 | `/v2/me`, `/v2/projects` for the single personal workspace/project |
| P5.7 | BL-02 transaction-context repair; context cleared on pool return; guessed-ID negative tests. Requires C2 ratification and specific written C3 owner authorization, followed by independent review |

**Exit:** CP001-A contract acceptance matrix green on real PostgreSQL (including refresh-only legacy cutover revocation, indexed lookup, cross-prefix compatibility, atomic refresh/device exchange, and replay/family revocation); auth negative matrix and Postgres RLS green. Both route families remain supported; `/oauth/*` retirement is explicitly out of scope.

### P6 — Control plane `/v2` admission (L)

**Goal:** a valid request creates exactly one durable run intent; nothing starts before admission. **Entry:** P2.3, P5.5.

| WP | Work |
|---|---|
| P6.1 | `POST /v2/runs`: bearer auth, server-derived project, full-SHA validation, profile/policy/image resolution, required Idempotency-Key, body fingerprint, conflict on mismatch |
| P6.2 | Immutable policy bundle persistence; `policy_digest` on the run |
| P6.3 | Reuse transactional Run/Attempt/Outbox; enforce ratified lifecycle and transition authorities |
| P6.4 | `GET /v2/runs/{id}` with three outcome axes; 404 for unauthorized IDs |
| P6.5 | Cancellation as intent; never claims termination before teardown evidence |
| P6.6 | Rate limits, request size caps, error envelope, audit events |
| P6.7 | Strict dispatch adapter targeting runner claims; test asserts the strict path never imports `SandboxExecutor`; `/v1` dev path unchanged and labelled |
| P6.8 | Production startup guards extended (Postgres, RLS, dispatcher, idempotency, signer configured) |
| P6.9 | OpenAPI diff check proves V1 unchanged |

**Exit:** M1-03/04/11 pass at API level; restart test keeps outbox intent.

### P7 — Runner protocol and source acquisition (L)

**Goal:** one eligible runner claims a valid assignment; no other runner can act on it. **Entry:** P2.4, P6.3.

| WP | Work |
|---|---|
| P7.1 | One-time expiring enrollment tokens, runner identity/key, revocation, drain |
| P7.2 | Capability/capacity reporting; profile/image eligibility matching |
| P7.3 | Atomic claim, lease, heartbeat sequence, fencing token, stale rejection; lease expiry → fence → new attempt |
| P7.4 | Assignment signing with a dedicated key and worker-side verification (replaces PILOT-006's reject-all restriction) |
| P7.5 | Runner agent loop in `worker/` (new module): enroll, claim, heartbeat, events, complete/fail |
| P7.6 | Host-side GitHub source broker; short-lived token never in guest, logs or receipt |
| P7.7 | Source inventory + digest: file/byte caps; traversal, symlink, submodule, LFS, nested `.git`, secret-file policy; deterministic digest; immutable block image for the guest |
| P7.8 | Durable local spool for events/evidence across runner restart |

**Tests:** duplicate claim, revoked runner, expired enrollment, stale lease/heartbeat, wrong tenant/attempt/digest, denied repo, limits, retry as new attempt (M1-12). **Exit:** protocol suite green against real control plane + Postgres.

### P8 — Real Firecracker/KVM execution — Gate B (XL)

**Goal:** one real attempt runs the pinned profile with enforced boundaries and measured teardown. **Entry:** D-10, P7.5. **Without a host this phase is BLOCKED; continue P9 offline-verifier work and P11 non-KVM hardening, never substitute dev runtimes.**

| WP | Work (Gate B plan AG-010…016) |
|---|---|
| P8.1 | Harden `provision_firecracker.sh` (already pins v1.18.0 and verifies SHA-256): record digests in evidence, verify jailer separately, add signature/provenance check where available; host hardening checklist. **Installing Firecracker/jailer on any machine requires separate owner approval for that specific authorized host** (not covered by PILOT-007) |
| P8.2 | NEW reproducible Firecracker guest image pipeline (kernel + rootfs with guest init, pinned Python/pytest; SBOM; signed digest manifest). `build_runtime_image.sh` builds the bwrap dev runtime image and stays as-is |
| P8.3 | Admission: cryptographic binary/kernel/rootfs digest verification, cgroups v2, nft, vsock, capacity reservation |
| P8.4 | Manager: jailer `--cgroup`/`--netns`, per-attempt CPU/memory/PID/IO limits, scratch disk, partial-start rollback, quarantine on uncertain state |
| P8.5 | Network: per-sandbox netns + tap, transactional nft apply/remove, default deny, metadata/private/link-local blocked |
| P8.6 | Real AF_VSOCK transport and authenticated guest-ready handshake bound to attempt, nonce and policy |
| P8.7 | Guest workload: deliver source artifact, run exact argv, bounded stdout/stderr/report, timeout |
| P8.8 | Teardown: 8 probes measure real enforcement objects; unknown = failure |
| P8.9 | Failure handling: guest crash, VMM kill, host restart recovery, cancel + force-kill deadline |
| P8.10 | Adversarial suite on KVM: host FS/process/socket, Docker socket, metadata egress, DNS, cross-VM, fork bomb, disk fill, output flood, malformed/replayed/oversized vsock (M1-05/06/07) |
| P8.11 | Gate B evidence bundle with all digests, retained outside the guest |

**Exit:** every checkbox in `PHASE_B_MICROVM_WORKER_GATE_B_PLAN.md` §7 passes with no skips. **Evidence:** REAL_KVM_TESTED + human security review.

### P9 — Evidence, receipt and offline verification (L)

**Goal:** receipts signed only from validated evidence; the offline verifier rejects every tamper/incomplete case. **Entry:** D-11, P2 ratifications (KVM-bound parts after P8).

| WP | Work |
|---|---|
| P9.1 | Attempt-scoped evidence manifest; host vs guest-reported classification; `assert_scoped`; chain v2 ledger + checkpoint |
| P9.2 | Trusted verifier: guest report treated as untrusted input; binds source/policy/runtime/attempt; requires full teardown record |
| P9.3 | Isolated signer; production refuses `file-dev`; key ID/fingerprint per ADR-0018 |
| P9.4 | Receipt v5 default for strict runs; v1–v4 verification retained; decide legacy `CURRENT_RECEIPT_VERSION` handling |
| P9.5 | Trust-anchor export and distribution |
| P9.6 | Immutable receipt storage + `/v2/runs/{id}/receipt` (bytes never rewritten) |
| P9.7 | Go and Python verifiers agree on all golden and tamper vectors |

**Tests:** valid; failed test with valid trust (M1-02); altered payload/artifact (M1-09); wrong key (M1-10); missing evidence; cross-run evidence; incomplete teardown (M1-08); dev signer in prod; network-disabled verification (M1-13). **Exit:** OFFLINE_VERIFIED on a separate clean machine.

### P10 — End-to-end integration and M1 acceptance (M)

**Goal:** the whole path works on real KVM and is independently verified. **Entry:** P4–P9 exits.

| WP | Work |
|---|---|
| P10.1 | Synthetic fixture repo with passing and deterministically failing pytest at pinned SHAs |
| P10.2 | `tests/e2e/m1/` harness: Go CLI → control plane → runner → KVM → receipt → offline verify |
| P10.3 | Execute M1-01…M1-15, including macOS/Windows client to Linux runner (M1-14) and no-KVM ineligibility (M1-15) |
| P10.4 | Reproducibility rerun from a clean checkout |
| P10.5 | Independent reviewer reports (systems, contract, security) |
| P10.6 | Evidence packet (M1 spec §6) with hashes; owner acceptance record |

**Exit:** **M1 ACCEPTED**, or BLOCKED with explicit reasons.

### P11 — Hardening: security, tenancy, reliability, load (L)

| WP | Work |
|---|---|
| P11.1 | Threat-model delta for all new boundaries (`docs/architecture/WORKFLO_THREAT_MODEL_V1.md`) |
| P11.2 | Full adversarial matrix (`QUALITY-RELEASE-GATES.md` §7) and credential-canary leak tests |
| P11.3 | Close inference privacy bypass: remove `direct` default, keep `cloud_llm.py` unwired, bypass regression tests |
| P11.4 | Chaos: dispatcher/API/runner restarts, Postgres restart, lease loss, duplicate delivery, teardown-probe failure → quarantine |
| P11.5 | Load: 15 users × 3 submissions, duplicates, constrained capacity, fairness, cancellation during provisioning/execution; record p95 latencies |
| P11.6 | Observability/redaction review |
| P11.7 | External security review of signer, runner host and tenancy (if funded) |

**Exit:** no unresolved critical/high; measurements recorded honestly.

### P12 — Packaging, release engineering and supply chain (M)

| WP | Work |
|---|---|
| P12.1 | Reproducible Go release builds on clean CI with version/commit/toolchain metadata |
| P12.2 | SHA-256 checksums, signed manifest, artifact attestations/Sigstore provenance, SBOMs (CLI, runner, guest image) |
| P12.3 | Archives: Linux tar.gz (deb/rpm later), macOS tarball (notarized if signing exists), Windows zip; unsigned artifacts labelled |
| P12.4 | Rewrite `packages/npm-workflo` as JS shim + per-platform optional binary packages; no Python, no network postinstall; confirm registry scope |
| P12.5 | Rewrite root `install.sh`/`install.ps1`/`setup.sh`: pinned download, checksum/signature verification, no silent privilege escalation |
| P12.6 | Runner package: Linux installer, systemd unit, dedicated user, config, enrollment command |
| P12.7 | Install/upgrade/rollback/uninstall tests on clean VMs per claimed platform, including npm/pnpm/Bun |
| P12.8 | Python CLI deprecation window (no deletion) |

**Exit:** install matrix (`QUALITY-RELEASE-GATES.md` §2) passes for claimed targets.

### P13 — Deployment and operations (L)

**Goal:** reproducible self-hosted pilot deployment with operational readiness.

| Environment | Purpose | Components |
|---|---|---|
| dev | Local development | Compose: control plane + Postgres; dev runtimes labelled DEV_ONLY |
| ci | Automated tests | GitHub Actions + Postgres service; protected KVM self-hosted job |
| staging-pilot | Pre-release validation | Owner host: control plane + Postgres + one KVM runner |
| pilot | Design-partner use | Self-hosted control plane, customer KVM runner(s) |

| WP | Work |
|---|---|
| P13.1 | `deploy/pilot/`: control-plane image, Compose/systemd bundle, migrations, TLS reverse proxy, secret-free env templates; audit and reuse what passes in `deploy/`, `infra/`, `docker-compose.yml` |
| P13.2 | Database: forward-only migrations, non-owner app role, RLS verification at startup, encrypted backups, restore drill |
| P13.3 | Key management: KEK, assignment key, receipt key separated; rotation/revocation procedures |
| P13.4 | Observability: redacted structured logs; metrics for admission latency, outbox age, lease expiries, VM provision time, teardown failures, quarantines, signer availability; health/readiness; alerts |
| P13.5 | Runbooks: install, enroll runner, rotate keys, drain/revoke, quarantine recovery, incident response, rollback, data deletion/retention |
| P13.6 | Promotion: tag → release pipeline → staging smoke (full M1 run) → owner approval → pilot |
| P13.7 | Rollback: retained binaries/images; migration compatibility rules |
| P13.8 | Relabel stale P4 hosted-inference runbooks unless re-adopted |

**Exit:** staging deployed from scratch using only runbooks; restore drill passes; full M1 run on staging.

### P14 — Pilot rollout and feedback (M, ongoing)

| WP | Work |
|---|---|
| P14.1 | Select design partner (D-13); agreement, data-flow disclosure, limitations list |
| P14.2 | Onboarding: CLI install, runner enrollment on partner KVM host, first run on partner repo |
| P14.3 | Support channel, weekly review, defect triage SLAs |
| P14.4 | Metrics: runs/week, verified-receipt rate, teardown failure rate, time to first verified receipt, feedback |
| P14.5 | Pilot exit review: continue / expand / stop; feeds P15 priorities |

**Exit:** **M2** — owner accepts the pilot outcome report.

### P15 — Post-pilot expansion toward beta (XL, sequenced)

Each item runs its own design → contract → implementation → V&V → release cycle.

| Order | Item | Gate |
|---|---|---|
| 15.1 | GitHub App: private repos, installation tokens, PR/commit checks bound to run + SHA | Connector acceptance (`QUALITY-RELEASE-GATES.md` §4) |
| 15.2 | Go runner migration, one host operation at a time, differential tests vs Python | Same Gate B on Go runner; never two managers |
| 15.3 | Node, Go and Java profiles; dependency preparation separate from sealed execution | Per-profile matrix (§6) |
| 15.4 | Organizations, membership, roles (Owner/Admin/Developer/Viewer), RLS extension | Tenancy acceptance (§10) |
| 15.5 | Dashboard on generated OpenAPI types; WCAG 2.2 AA | Browser/accessibility V&V |
| 15.6 | BYOK metadata-only AI (privacy broker, consent, ToolGateway) | Privacy gate (§8) |
| 15.7 | Agentic execution (ADR-0023 ratification, Phase A contracts) | Gates C–F |
| 15.8 | Advisory patch suggestions (ADR-0021) | Patch protocol tests |

**Exit:** **M3 Beta** go/no-go per `QUALITY-RELEASE-GATES.md` §13.

---

## 8. Verify, validate and rewrite — component disposition

Proposed dispositions, confirmed in P1.10. "REWRITE" means replace in place behind the same responsibility with parity tests and a migration note — never move/delete without a manifest and approval.

### 8.1 Applications and packages

| Component | Disposition | Phase | Verify before change |
|---|---|---|---|
| `apps/workflo-cli-go` | KEEP + EXTEND | P4 | Go tests, fuzz, cross-builds |
| `apps/workflo-cli` (Python) | FREEZE as reference → deprecate after parity | P4/P12 | Suite + golden transcripts |
| `apps/control-plane` | KEEP + EXTEND (`/v2`, runner API); HARDEN auth | P5–P7 | Suite + Postgres RLS + OpenAPI snapshot |
| `dispatch_service.py` | HARDEN: strict runner adapter; dev path labelled | P6 | Durable dispatch tests |
| `api/v1/voice.py`, `api/v1/inference.py` | FREEZE for pilot; privacy review before use | P11 | Payload capture tests |
| `worker/` | KEEP + HARDEN (real client, network, cgroups, vsock, teardown, runner agent) | P7–P8 | Fake suites + KVM |
| `apps/worker-engine` | KEEP pytest path; FREEZE agent/model/browser paths for pilot | P8/P11 | Engine tests |
| `packages/workflo-schema` | KEEP canonical; add V2 after ratification | P2 | Export check + tests |
| `packages/sandbox-isolation` | KEEP dev verifier; reuse v5 verify logic | P9 | Golden receipts |
| `packages/contracts` (TS) | KEEP as validated mirror | P2/P3 | Parity job |
| `packages/db`, `packages/events` | KEEP as SQL/ledger reference | — | Existing tests |
| `packages/sandbox`, `ingestor`, `executor` | FREEZE; retire after Gate B via manifest | P15 | CI stays green |
| `apps/sandbox-executor`, `packages/sandbox-runtime`, `supervisor/` | KEEP dev/CI only, labelled non-microVM | — | linux-gate |
| `packages/npm-workflo` | REWRITE as native-binary shim | P12 | Install matrix |
| `apps/dashboard` | FREEZE until M1, then EXTEND | P15 | Lint/build |
| `workflo-ai-integration/` | FREEZE; consolidate into worker in P15.6 | P15 | Dataflow review |
| `apps/agent-cli`, `apps/validation-cli`, `packages/probe-engine`, `packages/workflo-datahub`, `packages/cortex-auth`, `packages/workflo-utils` | AUDIT ownership and dependents in P1 | P1 | Dependency graph |
| `backend/`, `frontend/`, `action/`, `examples/`, `ci-templates/`, `infra/` | NO-TOUCH unless re-adopted | — | — |

### 8.2 CI workflows

| Workflow | Action |
|---|---|
| `native-cli.yml`, `workflo-cli.yml`, `control-plane.yml`, `worker.yml`, `ci.yml` | KEEP; make required; add Postgres and parity jobs |
| `linux-gate.yml` | KEEP (dev isolation gate, zero-skip pattern); label non-microVM |
| `security-scan.yml` | KEEP + govulncheck, pip-audit, secret scan, SBOM |
| `validate.yml` | AUDIT `continue-on-error`; final gate must fail on findings; confirm no source to non-local endpoints |
| `tenant-shield.yml` | AUDIT `continue-on-error`; classify Workflo vs legacy |
| `p4-gate4-real-artifacts.yml`, `p4-model-acceptance.yml` | FREEZE (model path deferred) |
| `cd.yml`, `workflo-npm.yml` | REWRITE for native release (P12) |
| `dashboard.yml` | KEEP |
| `benchmark.yml`, `agent-execution-demo.yml`, `cli.yml` | AUDIT ownership/relevance |
| NEW `gate-b.yml` | Protected KVM self-hosted job (P3.7/P8) |
| NEW `release.yml` | Signed, attested native release (P12) |

### 8.3 Scripts

| Script | Action |
|---|---|
| `scripts/bootstrap.sh`, `check.sh`, `baseline.sh`, `python-env.sh` | REWRITE into `make` targets with pinned tools |
| `scripts/linux/setup_env.sh`, `golden_run.sh`, `agent_golden_run.sh`, `planner_golden_run.sh`, `exit_gate_check.py` | KEEP as DEV gate; outputs labelled DEV_ONLY |
| `scripts/linux/provision_firecracker.sh` | HARDEN: already pins v1.18.0 + SHA-256; add evidence digest record, jailer verification, provenance |
| `scripts/linux/build_runtime_image.sh` | KEEP (bwrap dev runtime image); Firecracker guest image is a NEW pipeline in P8.2 |
| `scripts/linux/package_receipt_key.sh` | REWRITE for signer/trust-anchor design (D-11) |
| `scripts/linux/integration_change_demo.sh`, `demo_agent_execution.sh`, `diag_dnsmasq.sh` | KEEP as demos/diagnostics |
| `scripts/e2e_run.py`, `scripts/golden_run.py` | AUDIT; superseded by `tests/e2e/m1` |
| `scripts/release/*` | FREEZE; reuse receipt-bundle and teardown verification patterns |
| `scripts/dev/bootstrap-agent-worktrees.*` | REWRITE for single-implementer task branches |
| Root `install.sh`, `install.ps1`, `setup.sh` | REWRITE in P12 |

---

## 9. Testing and quality strategy

### 9.1 Layers

| Layer | Scope | Where |
|---|---|---|
| L0 Static | gofmt/vet/staticcheck, ruff/mypy, eslint/tsc, schema export, secret scan, dependency audit | Every PR |
| L1 Unit | CLI, config, auth, lifecycle, idempotency, fencing, protocol, policy, receipt, verifier, teardown logic | Every PR |
| L2 Contract | Python ↔ JSON Schema ↔ TS ↔ Go parity, golden API/CLI transcripts, receipt vectors | Every PR |
| L3 Service integration | Real Postgres/RLS, outbox restart, runner protocol and CLI against real API | Every PR (path-filtered) |
| L4 Platform | Real Firecracker/KVM boot, isolation, teardown | Protected KVM runner (P8+) |
| L5 Adversarial | Escapes, tenancy, credential canaries, tamper, replay | KVM runner + CI |
| L6 E2E | M1-01…M1-15 | KVM runner, release candidates |
| L7 Release | Clean install/upgrade/rollback, provenance, staging deploy | Release pipeline |
| L8 Load/chaos | 45-submission burst, restarts, lease loss | Staging |

### 9.2 Coverage targets

≥90% branch coverage for policy, lifecycle, idempotency/fencing, receipt verifier, teardown and credential handling; ≥80% line coverage elsewhere; mutation tests for signature check, policy denial, egress deny and teardown failure. Coverage never substitutes for real-environment gates.

### 9.3 Gates

| Gate | Name | Phase | Pass condition |
|---|---|---|---|
| G0 | Budget | all | Metered spend ≤ cap |
| G1 | Baseline | P1/P3 | Honest green CI; dispositions recorded |
| G2 | Contract | P2 | Ratified ADRs; approved `/v2` and CLI contracts; fixtures |
| G3 | CLI | P4/P5 | CLI + auth contract and negative tests |
| G4 | Admission/runner | P6/P7 | Idempotency, fencing, RLS, protocol suites |
| G5 | Gate B | P8 | Real KVM, no skips |
| G6 | Evidence/receipt | P9 | Offline verification + tamper suite |
| G7 | M1 | P10 | M1-01…M1-15 accepted |
| G8 | Hardening | P11 | No critical/high open; load measured |
| G9 | Release | P12 | Install matrix + provenance |
| G10 | Deployment | P13 | Runbook deploy, restore drill, staging M1 run |
| G11 | Pilot | P14 | Owner accepts pilot report |

### 9.4 Evidence record (every task)

Exact SHA, commands, exit codes, pass/fail/skip/not-run counts, environment class, artifact identities and digests, reviewer, limitations.

---

## 10. Security and privacy plan

1. Update the threat model at every boundary change (P5, P7, P8, P9, P13).
2. Principals (user, runner, GitHub source, API key) have separate credentials and scopes.
3. Assignment signing key, receipt signing key, master KEK and runner identity keys use separate storage, rotation and revocation; none enter the guest or any model context.
4. The customer runner fetches and executes source; the control plane stores metadata only.
5. No inference in the pilot; direct paths disabled (P11.3); BYOK only post-pilot with consent and metadata allowlist.
6. Tier 3 changes (auth, RLS, source custody, sandbox lifecycle, egress, capabilities, credentials, signing) need owner approval before and human review after.
7. Vulnerabilities follow `SECURITY.md`; critical/high findings block release.
8. Known items to resolve: OAuth envelope sealing, direct inference default, voice provider key storage review, assignment signature verification, path-only artifact pinning.

---

## 11. Pilot deployment architecture

```text
 Developer laptop (any OS)              Owner / customer infrastructure
 ┌──────────────┐  HTTPS   ┌──────────────────────────────────────────┐
 │ workflo CLI  │────────▶ │ Reverse proxy (TLS)                      │
 └──────────────┘          │  └─ control plane (container/systemd)    │
                           │      └─ PostgreSQL (RLS, backups)        │
                           │      └─ receipt/evidence store (local FS │
                           │         or customer object storage)      │
                           └───────────────▲──────────────────────────┘
                                           │ outbound only
                           ┌───────────────┴──────────────────────────┐
                           │ Linux x86_64 KVM host                    │
                           │  workflo runner (systemd, dedicated user)│
                           │  firecracker + jailer (pinned)           │
                           │  guest images (signed digests)           │
                           │  isolated signer process / KMS           │
                           └──────────────────────────────────────────┘
```

Zero Workflo-funded infrastructure: the control plane may be colocated with the runner host for the first pilot; evidence is stored locally by default.

---

## 12. Operations

| Area | Plan |
|---|---|
| Monitoring | Metrics from P13.4; alerts on outbox age, lease-expiry spikes, teardown failures, quarantined runners, signer unavailability, DB health |
| SLO proposals (not advertised) | 0 lost committed intents; 0 duplicate active VMs per attempt; 0 cross-tenant access; admission/status p95 < 1 s on the reference host |
| Backups | Nightly encrypted Postgres backups; restore drill at P13 exit, then quarterly |
| Incident response | Severity levels, owner on call, runner revoke/drain, key rotation, receipt revocation notes |
| Change management | Release notes with limitations; reviewed migrations; tested rollback |
| Retention | Evidence/receipt retention per tenant policy; audited export/delete flows |

---

## 13. Documentation plan

| Item | Phase |
|---|---|
| Banner Cortex and superseded docs; fix master-context `docs/api.md` reference | P3.8 |
| Update `DECISIONS-AND-STATUS.md` after every task | Continuous |
| User docs: install, auth, run, verify offline, runner setup, limitations | P12/P13 |
| Operator runbooks | P13.5 |
| API reference generated from OpenAPI (`/v1` + `/v2`) | P6/P12 |
| Data-flow statement per deployment mode | P13 |

---

## 14. Risk register

| Risk | Impact | Mitigation | Owner |
|---|---|---|---|
| No KVM host | M1 blocked | Secure D-10 during P1; continue non-KVM phases; never simulate | Owner |
| ADRs not ratified | Contract churn | Ratify D-02…D-07 at P2 entry | Owner |
| Implementer governance conflict | Conflicting writes | Resolve D-01 in P0 | Owner |
| Budget exhaustion | Stall | Metered ledger, small contexts, deterministic tests | Owner / implementer |
| Firecracker enforcement harder than expected | Slip | Follow Gate B order; early host spike | Implementer |
| Signer design delay | No trusted receipts | Decide D-11 before P9 | Owner |
| Hidden CI false-greens | False confidence | P1.3/P3.3 audit | Implementer + reviewer |
| Legacy inference privacy bypass | Source leakage | P11.3; model paths frozen | Implementer |
| Scope creep (dashboard, AI, languages) | Core path delayed | P15 only after M1/M2 | Owner |
| Single-person bus factor | Knowledge loss | Task records, runbooks, decision log | Owner |

---

## 15. Critical path and dependencies

```text
P0 → P1 → P2 ─┬─ P3 (parallel with P2 after P1.3/P1.4)
              ├─ P4 → P5 → P6 → P7 ─┐
              │                      ├─ P8 (needs D-10) ─┐
              └─ P9 (verifier + signer; KVM-bound parts after P8) ─┤
                                                                   └─ P10 (M1)
P10 → P11 → P12 → P13 → P14 (M2) → P15 (M3)
```

Critical path: **KVM host (D-10) → P8 → P10.** Secure the host during P1 so P8 can start as soon as P7 lands.

Indicative effort for one implementer (not a calendar commitment): P0–P3 ≈ 3–4 weeks; P4–P7 ≈ 5–7 weeks; P8 ≈ 3–5 weeks on real hardware; P9–P10 ≈ 2–3 weeks; P11–P14 ≈ 4–6 weeks.

---

## 16. Immediate next actions

Completed (recorded in `docs/pilot/DECISIONS-AND-STATUS.md`):

- Plan and runbook approved, D-01 resolved — PILOT-007.
- Integration base frozen at `639199678e403bde7e3060efcb563c3113f4e160` (worktree branch `impl/p0-baseline`) — PILOT-008.
- P1.1–P1.9 baseline work: environment, suite reruns, RLS validation, security spot-check, CI and script audits — PILOT-008.
- P1.10 disposition matrix drafted — `docs/pilot/baseline/DISPOSITION.md`.
- P2-01 interface draft prepared (not approved) — `docs/pilot/contracts/M1-INTERFACE-DRAFT.md`.

Next, in order:

1. **Checkpoint C1:** independent reviewer ACCEPTED the baseline at `2deb946` (PILOT-011). Product-owner authorization for foundation-only P3 and P2/C2 reconciliation is recorded in PILOT-012; see `NEXT-STAGE-CONTRACTS.md` and issued task contracts. BL-02/P5 and donor integration remain excluded.
2. After C1: P3 foundation fixes that change no product semantics — CI-09 vitest exit-code masking, PostgreSQL service in `control-plane.yml`, dependency/secret scanning.
3. **Checkpoint C2:** ratify ADR-0015…0020; decide the open items in the interface draft (§12).
4. After C2 and Tier 3 approval: P5 security fixes (BL-02, SEC-01/02/03/05).
5. In parallel: owner secures the KVM test host (D-10, `docs/pilot/KVM-TEST-HOST-REQUIREMENTS.md`). Firecracker/jailer installation awaits separate approval in P8.1.

No production code is written before C1 is accepted.

---

## 17. Traceability to source documents

| This plan | Primary sources |
|---|---|
| §1 End goal | `WORKFLO-PILOT-MASTER-CONTEXT.md` §2, §18; `MILESTONE-01-NATIVE-CLI-FIRECRACKER-RECEIPT.md`; `blueprint/09` §1, §14 |
| §2 Baseline | `docs/pilot/DECISIONS-AND-STATUS.md`; `API-CONTRACT-FREEZE-M1.md` §1; `implementation/BLUEPRINT_STATUS.md`; source at `6391996` |
| §3 Architecture | `PRODUCT-ARCHITECTURE.md`; ADR-0022, ADR-0024; master context §5 |
| §5 Operating model | Master context §1, §10; `AGENT-OPERATING-MODEL.md`; `BUDGET-7-50-EXECUTION-PLAN.md` |
| §6 Decisions | `docs/adr/README.md`; `blueprint/08`; master context §4.3 |
| P2 | `API-CONTRACT-FREEZE-M1.md`; `CLI-PRODUCT-SPEC.md`; ADR-0015…0020 |
| P4–P5 | `CLI-PRODUCT-SPEC.md`; master context Stages 2–3 |
| P6–P7 | `API-CONTRACT-FREEZE-M1.md` §3–§8; master context Stages 4–5 |
| P8 | `implementation/PHASE_B_MICROVM_WORKER_GATE_B_PLAN.md`; `workflo/microvm_slice.md`; ADR-0022 |
| P9 | ADR-0016, ADR-0018, ADR-0020; master context Stage 7 |
| P10 | `MILESTONE-01-*.md` §5–§8 |
| P11 | `QUALITY-RELEASE-GATES.md` §7–§11; `architecture/WORKFLO_THREAT_MODEL_V1.md` |
| P12 | `CLI-PRODUCT-SPEC.md` §6; `QUALITY-RELEASE-GATES.md` §2, §12; `REPOSITORY-STRUCTURE.md` §7 |
| P13 | `PRODUCT-ARCHITECTURE.md` §10, §12; `architecture/WORKFLO_MVP_ARCHITECTURE_V1.md` §16–17; `release/P4_DEPLOYMENT_RUNBOOK.md` (patterns only) |
| P15 | `agent-workspace/README.md` §9; `implementation/AGENTIC_EXECUTION_PHASE_PLAN_V1.md`; ADR-0021, ADR-0023; `DASHBOARD-DESIGN-SYSTEM-PREPARATION.md` |
