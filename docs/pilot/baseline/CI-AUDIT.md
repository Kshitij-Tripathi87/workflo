# P1-07 — CI Workflow Audit (17 workflows)

**Base:** `6391996` · **Method:** static reading of `.github/workflows/*.yml` (triggers, commands, skips, error suppression, action pinning, secrets, product scope). Workflows were **not** executed on GitHub by this audit; local reruns of their test commands are in `BASELINE-REPORT.md`.

## 1. Inventory

| Workflow | Triggers | Scope | What it gates | Observations | Proposed action |
|---|---|---|---|---|---|
| `ci.yml` | PR, push, dispatch | Mixed | Cortex `backend/` ruff/mypy/pytest, pnpm checks, Next.js matrix, workspace, docker-build, schema export | Former `\|\| true` removed (comment confirms); runs Cortex `backend/` tests as part of the primary gate | KEEP; split Workflo vs Cortex jobs so Workflo required checks are explicit |
| `native-cli.yml` | PR, push (path-filtered) | Workflo | Go gofmt, `go test -race`, vet, real FastAPI health integration, cross-builds | Matches local results | KEEP; make required |
| `workflo-cli.yml` | PR, push | Workflo | Python CLI tests; dry-run smoke commands | Uses `secrets.` (3 references) — confirm no secret needed for PR runs | KEEP |
| `control-plane.yml` | PR, push, dispatch | Workflo | Control-plane pytest | **No PostgreSQL service and no `WORKFLO_TEST_POSTGRES_URL`** → the RLS integration test is always skipped (BL-01) | HARDEN (P3.5): add Postgres service, owner/runtime roles, make test non-skipping |
| `worker.yml` | PR, push | Workflo | worker-engine, sandbox-runtime smoke, worker host tests | KVM tests skip by design (honest non-proof) | KEEP; Gate B moves to new protected `gate-b.yml` |
| `linux-gate.yml` | PR, push, dispatch | Workflo (dev runtime) | bwrap/namespace isolation, zero-skip policy, golden runs, receipt + tamper verification | Three `\|\| true` are cleanup/ownership fix-ups and a best-effort key search, not test suppression | KEEP; label outputs non-microVM |
| `security-scan.yml` | PR, push, dispatch | Mixed | bandit | No dependency audit (pip-audit/govulncheck/pnpm audit), no secret scanning, no SBOM | EXTEND (P3.6) |
| `validate.yml` | PR, push, dispatch | Workflo tooling | `validate-phase2` architecture review; optional LLM via `secrets.VLLM_ENDPOINT` | `continue-on-error: true` on the review step is **compensated**: a final step fails the job when `steps.validate.outcome == 'failure'`. Sends diff/context to a configured remote model endpoint when the secret is set — privacy review needed | KEEP gate logic; review data flow (SEC-06 family) |
| `tenant-shield.yml` ("Workflo QA") | PR, push, nightly, dispatch | Workflo action | Composite `action.yml` dry-run; fail-closed test with unreachable runtime | `continue-on-error: true` is **intentional**: the next step asserts the outcome was `failure` (negative test). Not a false-green | KEEP; rename file to match product later |
| `dashboard.yml` | PR, push | Workflo UI | `npm install` + `npm run build` | Uses `npm install`, not `npm ci`/frozen pnpm lockfile — non-reproducible | HARDEN: frozen lockfile |
| `workflo-npm.yml` | PR, push, release | Distribution | Builds Python wheels into npm package | Encodes the Python-venv npm design ADR-0024 replaces; `\|\| true` only on diagnostics | REWRITE in P12 |
| `cd.yml` | push, dispatch | **Cortex** | Builds/pushes `backend/` and `frontend/` images to GHCR | Not Workflo | FREEZE/relabel; Workflo release in new `release.yml` (P12) |
| `benchmark.yml` | weekly, dispatch | **Cortex** | `backend/` benchmark | Source of synthetic benchmark numbers | FREEZE/relabel |
| `cli.yml` ("CLI Agent CI") | PR, push | Adjacent (`apps/agent-cli`) | agent-cli pytest | Ownership unclear | AUDIT ownership (P1 disposition) |
| `agent-execution-demo.yml` | dispatch | Workflo demo | Dev-runtime agent demo | **One unpinned action** (`actions/upload-artifact@v4`) — only unpinned `uses:` in the repo | Pin by SHA |
| `p4-gate4-real-artifacts.yml` | dispatch, self-hosted | Workflo model path | Real GGUF/image gate | Deferred scope; `\|\| true` only in cleanup | FREEZE |
| `p4-model-acceptance.yml` | dispatch, self-hosted | Workflo model path | Protected real-model acceptance | 7 secret references; deferred scope | FREEZE |

## 2. Findings

| ID | Severity | Finding |
|---|---|---|
| CI-01 | High | Real-PostgreSQL RLS test never runs in CI (BL-01) |
| CI-02 | Medium | No dependency-vulnerability, secret-scanning or SBOM jobs |
| CI-03 | Medium | No protected real-KVM job exists; Gate B cannot be produced by CI today (expected until D-10) |
| CI-04 | Medium | Primary `ci.yml` mixes Cortex and Workflo gates; Workflo required checks not explicit |
| CI-05 | Low | Dashboard build not lockfile-frozen |
| CI-06 | Low | One unpinned third-party action (`agent-execution-demo.yml`) |
| CI-09 | **High** | **False-green confirmed:** in `@workflo/db`, `@workflo/events` and `@workflo/executor` a deliberately failing vitest test exits 0 because the embedded-postgres `globalSetup` (`async-exit-hook`) overrides the exit code; `ci.yml` `pnpm check`/`pnpm test` therefore cannot fail on those packages' test failures (observed live: executor 1 failed, command exit 0) |
| CI-07 | Info | Both `continue-on-error` uses are compensated by explicit outcome assertions |
| CI-08 | Info | All other `\|\| true` occurrences are cleanup/diagnostics, not test suppression |

Branch-protection/required-check settings live in GitHub repository settings and were not visible to this audit; the owner should export them for P3.3.
