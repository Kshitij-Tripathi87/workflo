# P1-10 — Component Disposition Matrix

**Base:** `639199678e403bde7e3060efcb563c3113f4e160` · **Status:** Component dispositions and ordering accepted by the owner in the conditional C1 review, with the two classifications below. Final baseline/evidence acceptance remains pending; nothing here authorizes production changes.
**Inputs:** `BASELINE-REPORT.md`, `RLS-VALIDATION.md`, `SECURITY-SPOT-CHECK.md`, `CI-AUDIT.md`, `SCRIPT-AUDIT.md`, `PRODUCT_BOUNDARIES.md`, ADR-0022/0024, dependency scan of `pyproject.toml`/`package.json` and workflow references (§5).

## 1. Disposition vocabulary

| Disposition | Meaning | Allowed changes |
|---|---|---|
| **KEEP** | Fit for purpose on the M1 path; extend additively | New features behind tests; no semantic breaks |
| **HARDEN** | Keep the component, but fix verified defects/gaps before it is relied on | Targeted fixes + regression tests (Tier 3 where security-relevant) |
| **REWRITE** | Replace in place behind the same responsibility, with parity tests and a migration note | New implementation; old one kept until parity is proven |
| **FREEZE** | Keep working and CI-green; no capability investment in the pilot | Security/bug fixes only |
| **NEW** | Does not exist; must be created | Per task contract |
| **RETIRE (later)** | Remove only after a migration manifest, impact analysis and owner approval | None now |
| **NO-TOUCH** | Adjacent product or historical; outside Workflo pilot scope | None |

No directory is moved, renamed or deleted by any disposition (AGENTS.md rule 3).

## 2. Applications and packages

| Component | Path | Baseline evidence | Disposition | Reason | Depended on by | Implementation implication (phase) |
|---|---|---|---|---|---|---|
| Native Go CLI | `apps/workflo-cli-go` | 21 tests + 33 subtests pass; vet/gofmt clean; 3 CGO-free cross-builds | **KEEP** | ADR-0024 canonical CLI; small, tested, fail-closed foundation | none (leaf) | Extend per approved CLI contract (P4); internal restructure inside same module |
| Python CLI | `apps/workflo-cli` | 148 pass | **FREEZE** → RETIRE (later) | Behavior reference until Go parity (ADR-0024 §8) | npm wrapper, installers, `linux-gate.yml`, dev golden runs | Capture golden transcripts (P2.11); no new features; deprecate after P12 parity |
| Control plane | `apps/control-plane` | 185 pass, 1 skip; real-PG test fails | **HARDEN** + extend | Durable Run/Attempt/Outbox and startup guards are sound; verified defects BL-02, SEC-01/02/03/05, BL-04 | CLIs (V1), dashboard, voice | Fix BL-02, SEC-01..03, SEC-05 (Tier 3, P5) before `/v2`; then add `/v2` user + runner API (P6/P7) |
| ↳ dispatch service | `app/services/dispatch_service.py` | Outbox tests pass; calls `SandboxExecutor` | **HARDEN** | Keep transactional outbox; strict path must target enrolled runners | `/v1/runs` | Add strict runner adapter; test proves strict path never imports `SandboxExecutor` (P6.7) |
| ↳ OAuth/auth | `app/api/oauth.py`, `app/api/v1/auth.py` | SEC-01/02/03 source-confirmed by reviewer | **HARDEN** (Tier 3) | O(N×PBKDF2) refresh scan; mixed sealed/unsealed storage; no reuse detection | CLI device flow | Indexed lookup ID + single sealed representation + family revocation, with migration (P5.1/P5.3) |
| ↳ API-key service | `app/services/api_key_service.py` | BL-02 reproduced on real PostgreSQL | **HARDEN** (Tier 3) | Commit-then-refresh loses tenant context under FORCE RLS | `/v1` API keys, bootstrap | Fix + make RLS test mandatory in CI (P3.5/P5.7); audit other commit-then-read paths |
| ↳ RLS SQL | `db/rls/001_tenant_rls.sql` | SQL isolation holds on 7 tables | **KEEP** + extend | Correct FORCE RLS; 8 tables uncovered | all tenant tables | Decide per-table RLS for `org_data_keys`, `oauth_tokens`, `users`, etc. (BL-04, P5.7) |
| ↳ voice / inference routes | `app/api/v1/voice.py`, `inference.py` | Keys envelope-encrypted (SEC-10) | **FREEZE** | Not on M1 path; privacy review needed before use | dashboard Voice QA | No changes in pilot; privacy review in P11 |
| Firecracker host | `worker/` | 143 pass, 3 KVM/nft skips (honest) | **HARDEN** + extend | Correct typed-host design; enforcement gaps (no cgroup/netns, path-only pinning, no assignment verifier) | none yet (not wired to control plane) | Runner agent loop (P7.5), assignment verification (P7.4), real enforcement + vsock + teardown (P8). Real-KVM acceptance BLOCKED on D-10 |
| Guest engine | `apps/worker-engine` | 204 pass | **KEEP** (pytest path) / **FREEZE** (agent, model, browser paths) | Deterministic pytest is the only M1 guest workload | `worker.yml` | Pilot profile wiring (P8.7); keep `model/cloud_llm.py` unwired (SEC-06) |
| Canonical contracts | `packages/workflo-schema` | 312 pass; 24 schemas current | **KEEP** + extend | ADR-0015 authority (pending ratification) | every Python component | Add `SourceSpecV2` etc. only after C2 approval (P2) |
| Dev receipts / isolation | `packages/sandbox-isolation` | Used by schema + CLI tests | **KEEP** (dev) | v5 verify logic reusable; `file-dev` signer is dev-only | `sandbox-executor`, Python CLI | Reuse verifier logic for parity tests (P9.7); never production signer |
| Probe engine | `packages/probe-engine` | Installed by CLI/worker CI | **FREEZE** | Supports dev sandbox stack and worker engine; not on M1 critical path | `workflo-cli`, `worker-engine` | No changes; keep CI-green |
| Cortex auth helpers | `packages/cortex-auth` | Python CLI dependency | **FREEZE** | Legacy naming; used only by Python CLI | `workflo-cli` | No changes; retires with Python CLI |
| Shared utils | `packages/workflo-utils` | Installed in 7 workflows | **KEEP** | Shared Python utilities used by control plane and worker engine | control plane, worker engine, agent-cli, datahub | No pilot changes expected |
| Docker dev executor | `apps/sandbox-executor` | Imported by control plane dispatch | **FREEZE** (dev/CI only) | ADR-0022: never production; still the `/v1` dev path | control plane, Python CLI | Label runs non-microVM; strict path must not use it |
| Namespace runtime | `packages/sandbox-runtime` | Gateway smoke 2 pass; `linux-gate.yml` | **FREEZE** (dev/CI only) | Dev isolation gate; zero-skip pattern worth preserving | Python CLI, supervisor | No capability investment |
| Dev supervisor | `supervisor/` | Python CLI dependency | **FREEZE** (dev/CI only) | Same as above | Python CLI | — |
| TS contracts mirror | `packages/contracts` | 59 vitest pass | **KEEP** (validated mirror) | ADR-0015 web mirror | dashboard (future) | Add parity job (P3.4) |
| TS db / events | `packages/db`, `packages/events` | 27 / 26 pass **but exit codes masked (CI-09)** | **HARDEN** (test harness only) → FREEZE | SQL/ledger reference worth keeping; false-green must be fixed so their tests can fail | executor, ingestor | Fix embedded-postgres exit-code masking (P3.3); no runtime use |
| TS sandbox / ingestor / executor | `packages/sandbox`, `ingestor`, `executor` | 35 / 11 / 14+1 failed (flaky, masked) | **FREEZE** (executor harness: HARDEN with db/events) | Superseded by Firecracker path (ADR-0015 §4) | — | Fix harness exit code; RETIRE after Gate B via manifest |
| npm wrapper | `packages/npm-workflo` | Postinstall creates Python venv | **REWRITE** | ADR-0024: native binaries, no Python | `workflo-npm.yml` | Platform-binary shim (P12.4) |
| Dashboard | `apps/dashboard` | lint/build pass | **FREEZE** until M1 | ADR-0024 §10 gate | — | P15.5 on generated OpenAPI types |
| AI integration | `workflo-ai-integration` | Worker-engine dependency | **FREEZE** | Model path deferred | `worker-engine` | Consolidate in P15.6 |
| Agent CLI | `apps/agent-cli` (`workflo-agent`) | Tested only by `cli.yml`; no dependents | **FREEZE** | Historical Workflo agent-CLI prototype; owner classification accepted in conditional C1 review | none | No new features; keep existing tests/CI working; never a second canonical CLI. Retirement needs a separate ownership/dependency review |
| Architecture review CLI | `apps/validation-cli` (`validate-phase2`) | Used by `validate.yml` | **FREEZE** | Internal tooling; may send repo context to a configured model endpoint | none | Privacy review of `validate.yml` data flow |
| DataHub client | `packages/workflo-datahub` | No CI, no dependents | **NO-TOUCH** | Adjacent DataHub/Cortex integration, outside Workflo Trust MVP; owner classification accepted in conditional C1 review | none | Preserve files; no pilot work, movement or deletion. Ownership changes require a separate product decision |
| Go runner | `apps/workflo-runner-go` | absent | **NEW** (post-pilot) | ADR-0024 incremental migration | — | P15.2, only after Python-host Gate B |
| Go protocol bindings | `packages/workflo-protocol-go` | absent | **NEW** | Generated/validated from canonical schemas | Go CLI | P4.5 after C2 |
| Guest image pipeline | (new) | absent | **NEW** | No reproducible Firecracker kernel/rootfs build exists | `worker/` | P8.2 |
| E2E M1 harness | `tests/e2e/m1/` | absent | **NEW** | Required for M1-01…M1-15 | — | P10.2 |
| Adjacent / historical | `backend/`, `frontend/`, `action/`, `examples/`, `ci-templates/`, `infra/` | — | **NO-TOUCH** | Cortex Autopilot or historical | — | None |

## 3. CI workflows

| Workflow | Disposition | Reason / implication |
|---|---|---|
| `native-cli.yml` | KEEP | Make required |
| `workflo-cli.yml`, `worker.yml` | KEEP | Make required |
| `control-plane.yml` | HARDEN | Add PostgreSQL service + `WORKFLO_TEST_POSTGRES_URL`; RLS test mandatory (CI-01) |
| `ci.yml` | HARDEN | Separate Workflo vs Cortex jobs; `pnpm test` cannot be trusted until CI-09 fixed |
| `linux-gate.yml` | KEEP | Dev isolation gate; outputs labelled non-microVM |
| `security-scan.yml` | HARDEN | Add pip-audit, govulncheck, pnpm audit, secret scan, SBOM (CI-02) |
| `dashboard.yml` | HARDEN | Use lockfile-frozen install (CI-05) |
| `validate.yml`, `tenant-shield.yml` | KEEP | `continue-on-error` compensated; privacy review of `validate.yml` model data flow |
| `agent-execution-demo.yml` | HARDEN | Pin `upload-artifact` by SHA (CI-06) |
| `workflo-npm.yml` | REWRITE | Native-binary distribution (P12) |
| `cd.yml`, `benchmark.yml` | FREEZE | Cortex; relabel |
| `cli.yml` | FREEZE | Follows `apps/agent-cli` decision |
| `p4-gate4-real-artifacts.yml`, `p4-model-acceptance.yml` | FREEZE | Model path deferred |
| `gate-b.yml`, `release.yml` | NEW | P3.7 / P12 |

## 4. Scripts

| Script | Disposition | Reason |
|---|---|---|
| `scripts/baseline.sh` | REWRITE | Placeholder (SC-01) |
| `scripts/bootstrap.sh`, `check.sh`, `python-env.sh` | REWRITE | TS-only / not frozen; replace with `make` targets (P3.2) |
| `scripts/linux/setup_env.sh`, `golden_run.sh`, `agent_golden_run.sh`, `planner_golden_run.sh`, `exit_gate_check.py` | KEEP (dev gate) | Used by `linux-gate.yml` |
| `scripts/linux/provision_firecracker.sh` | HARDEN | Already pins v1.18.0 + SHA-256; add digest evidence, jailer verification (P8.1; installation itself needs separate approval) |
| `scripts/linux/build_runtime_image.sh` | KEEP (dev) | Builds bwrap image; Firecracker guest pipeline is NEW |
| `scripts/linux/package_receipt_key.sh` | REWRITE | After signer decision D-11 |
| `scripts/linux/integration_change_demo.sh`, `demo_agent_execution.sh`, `diag_dnsmasq.sh` | KEEP | Demos/diagnostics |
| `scripts/e2e_run.py`, `golden_run.py` | FREEZE | Superseded by `tests/e2e/m1` |
| `scripts/release/*` | FREEZE | Model gate; reuse fail-closed patterns |
| `scripts/dev/bootstrap-agent-worktrees.*` | REWRITE | Encodes superseded staffing |
| `scripts/ci/docker_build_retry.sh` | KEEP | — |
| `install.sh`, `install.ps1`, `setup.sh` | REWRITE (P12) / audit `setup.sh` | Python-venv installers contradict native goal |

## 5. Dependency scan method

For each package, its distribution name was searched in every `pyproject.toml`/`package.json` (excluding its own and `node_modules`), and its path in `.github/workflows/*.yml`. Results are summarized in the "Depended on by" column. Example: `packages/workflo-utils` is depended on by the control plane, worker engine, agent CLI and DataHub client and installed in 7 workflows; `packages/workflo-datahub` and `apps/agent-cli` have no dependents.

## 6. Ordered implication for the next phases (after C1)

1. **P3 (no product semantics):** fix CI-09 harness exit codes; add PostgreSQL to `control-plane.yml`; dependency/secret scanning; script `make` surface.
2. **P5 (Tier 3, owner approval first):** BL-02, SEC-01, SEC-02, SEC-03, SEC-05, BL-04 decisions.
3. **P2/C2:** interface approval before any `/v2`, runner, or Go protocol work.
4. **P7/P8:** worker hardening; real-KVM acceptance remains BLOCKED on D-10.

## 7. C1 disposition decisions and remaining checkpoint

1. The owner accepted the proposed dispositions, with `apps/agent-cli` classified FREEZE and `packages/workflo-datahub` classified NO-TOUCH as recorded above.
2. The owner accepted the ordering in §6: CI-09, mandatory PostgreSQL integration, then dependency/secret scanning, before sensitive production fixes under their own approvals and independent review.
3. Final C1 closure still requires the command/exit-code evidence correction, manifest verification, documentation PR CI inspection and explicit owner acceptance of the baseline evidence. Disposition acceptance alone does not authorize P3 or P5.
