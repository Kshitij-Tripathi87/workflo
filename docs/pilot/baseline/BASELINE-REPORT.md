# P1 Baseline Verification Report

**Tasks:** P0-01, P1-01 … P1-06 (master plan P1)  
**Base commit:** `639199678e403bde7e3060efcb563c3113f4e160` (`origin/main`, worktree branch `impl/p0-baseline`)  
**Run date:** 30 November – 1 December 2026  
**Implementation agent:** Codex CLI agent (PILOT-007). **Independent review:** pending (ChatGPT GPT-6, review-only).  
**Evidence:** `docs/pilot/evidence/P1-baseline/` (`SHA256SUMS` covers every file; local paths and hostname redacted to `<repo>`/`<host>` before hashing).  
**Evidence class for everything in this report:** MOCK_TESTED or LOCAL_INTEGRATION_TESTED. **Nothing here is REAL_KVM_TESTED, independently approved or accepted.**

## 1. Environment (P1-01)

| Item | Value |
|---|---|
| Host | WSL2, kernel `6.18.58.1-microsoft-standard-WSL2`, Ubuntu 26.04.1 LTS, x86_64, 12 vCPU, 7 GB RAM |
| `/dev/kvm` | **Absent** (nested virtualization not enabled; not approved) |
| Firecracker / jailer / nft | Not installed |
| Go | 1.25.5 (matches `apps/workflo-cli-go/go.mod`); official tarball, SHA-256 checked against `go.dev/dl` JSON: OK |
| PostgreSQL | 16.16 built from official source; SHA-256 checked against published `.sha256`: OK. Configured `--without-readline --without-icu` (no system headers; no sudo) |
| pnpm | 9.12.0 (matches root `packageManager`); npm integrity `sha512-Sr9yUITX…Lqyg==` |
| Python | CPython 3.11.18 and 3.12.16 via uv 0.13.8 (CI uses 3.11) |
| Install location | `.worktrees/.toolchains/` (excluded via `.git/info/exclude`), venvs in `/tmp/wf-venvs` |
| Docker | Not usable (WSL integration error); not needed for these tasks |

Commands: see `commands` notes in §6. Toolchain downloads ran with explicit owner approval (PILOT-007).

## 2. Clean worktree (P0-01)

| Item | Value |
|---|---|
| Existing checkout | `<repo>`, branch `pilot/autonomous-single-agent-implementation`, HEAD `8a21d4b9bd089bbfafc752b4e14d1561e827f473`, 1,225 uncommitted status entries |
| Preservation proof | `git status --porcelain` and `git diff` SHA-256 recorded before (`original-checkout-before.txt`) and re-checked after; stash count 0. No reset/clean/stash/checkout performed |
| New worktree | `.worktrees/impl-p0-baseline`, branch `impl/p0-baseline`, base `639199678e403bde7e3060efcb563c3113f4e160`, clean at creation |
| Note | A stale, prunable worktree entry `workflo-phase1` (`9667c1d`) already existed; left untouched |

## 3. Test-count verification (P1-02 … P1-06)

Reported counts come from `docs/pilot/DECISIONS-AND-STATUS.md` (PILOT-003…006).

| Suite (CI command) | Reported | Observed | Exit | Match |
|---|---|---|---|---|
| Schema export `export_schemas.py --check` | 24 current | 24 up to date | 0 | Yes |
| Schema tests `pytest -q packages/workflo-schema/tests` | 312 passed, 3 warnings | 312 passed, 3 warnings | 0 | Yes |
| Python CLI `pytest tests/ -q --timeout=120` | 148 passed, 1 warning | 148 passed, 1 warning | 0 | Yes |
| Control plane `pytest -q` | 185 passed, 1 skipped | 185 passed, 1 skipped | 0 | Yes — the skip is the real-PostgreSQL RLS test (§4) |
| Worker engine `pytest -q apps/worker-engine/tests` | 204 passed | 204 passed | 0 | Yes |
| Sandbox gateway smoke | 2 passed | 2 passed | 0 | Yes |
| Worker host `pytest -q worker/tests` | 143 passed, 3 skipped | 143 passed, 3 skipped | 0 | Yes — skips: 2× `/dev/kvm` not accessible, 1× `nft` absent (documented non-proof) |
| Go CLI `go test -race -count=1 ./...` | 21 tests + 33 subtests/seeds | 21 passed, 33 subtests passed | 0 | Yes |
| `gofmt -l cmd internal` | clean | clean | 0 | Yes |
| `go vet ./...` | pass | pass | 0 | Yes |
| Cross-builds (CGO off) linux/amd64, darwin/arm64, windows/amd64 | pass | pass; Linux ELF has no `INTERP` header | 0 | Yes |

Binary digests (local `-trimpath` builds, not release artifacts): linux/amd64 `ac602607…f1`, darwin/arm64 `e046c70b…c3`, windows/amd64 `736a8f41…ac` (full values in evidence log).

**Execution note:** the default sandbox blocks local sockets. In it, two Go tests panic in `httptest` (`listen tcp6 [::1]:0: operation not permitted`) and the control-plane suite stalls. The suites above were rerun with sockets permitted using identical commands; `go-test-sandboxed.json` retains the sandboxed failure for transparency. These are environment effects, not product defects.

**TypeScript and dashboard (P1-06):**

| Suite (CI command) | Observed | Exit | Notes |
|---|---|---|---|
| `pnpm install --frozen-lockfile` | OK (6m55s) | 0 | Runs `packages/npm-workflo` postinstall (creates its Python venv) |
| `pnpm check` (`turbo run lint`, `typecheck`, `test`) | lint 7/7, typecheck 6/6, test 7/7 tasks "successful" | 0 | **False-green:** `@workflo/executor` reported `1 failed \| 14 passed` (adversarial "app crashes at startup → CRASHED", got `READY_TIMEOUT`) yet the task and command exited 0 |
| Per-package vitest counts | sandbox 35, contracts 59, ingestor 11, db 27, events 26 passed; executor 14 passed / 1 failed | — | db/events/executor counts are only trustworthy as printed output, not exit codes (CI-09) |
| `@workflo/executor` adversarial file rerun directly | 4 passed | 0 | Failure is timing-flaky on this host |
| Exit-code diagnostic (temporary deliberately failing test, deleted) | `executor`, `db`, `events`: failing test → exit **0**; same test without `globalSetup` → exit 1 | — | **CI-09:** the embedded-postgres `globalSetup` (which depends on `async-exit-hook`) masks vitest failure exit codes in all three packages, so CI `pnpm test` cannot fail on test failures there |
| `apps/dashboard` `npm ci` / `npm run lint` / `npm run build` | OK; routes include `/voice` | 0 / 0 / 0 | — |

**BLOCKED (P1.9):** Python CLI dev-runtime golden runs need root/bwrap privileges unavailable without sudo in this environment.

## 4. PostgreSQL tenant isolation (P1-05)

See `RLS-VALIDATION.md`. Summary: database-level isolation holds for the 7 protected tables, but the repository's only real-PostgreSQL test **fails** and is **never executed in CI**, and API-key creation is broken under real FORCE RLS.

## 5. Findings summary

| ID | Severity (proposed) | Finding | Detail |
|---|---|---|---|
| BL-01 | High | Real-PostgreSQL RLS test is never run in CI; no workflow sets `WORKFLO_TEST_POSTGRES_URL`, contradicting the test docstring | RLS-VALIDATION §2 |
| BL-02 | High (availability, fail-closed) | `ApiKeyService.create_key` commits (resetting the transaction-local tenant GUC) then `refresh()`es outside tenant context → FORCE RLS hides the row → key creation fails on production-configured PostgreSQL | RLS-VALIDATION §3 |
| BL-03 | Low | RLS test asserts 8 policies; code requires 9 since `7bd925c` (2026-11-12) added `tenant_isolation_run_attempts` — stale assertion | RLS-VALIDATION §2 |
| BL-04 | Medium | 8 tables without RLS, including `organizations`, `org_data_keys`, `users`, `oauth_tokens`, `dispatch_outbox` | RLS-VALIDATION §4 |
| CI-09 | **High** | Vitest failures exit 0 in `@workflo/db`, `@workflo/events`, `@workflo/executor` (embedded-postgres global setup), so `pnpm test`/`pnpm check` and CI are false-green for those packages | §3 TypeScript table |
| BL-05 | Low | `@workflo/executor` adversarial crash-detection test is timing-flaky | §3 TypeScript table |
| SEC-* | various | Security spot-check findings | `SECURITY-SPOT-CHECK.md` |
| CI-* | various | CI audit findings | `CI-AUDIT.md` |
| SC-* | various | Script audit findings | `SCRIPT-AUDIT.md` |

No product code was changed. Fixes require task contracts after checkpoint C1.

## 6. Historical command summary and fresh C1 replay

The historical list below is abridged and does not independently establish operating-system exit codes. The C1 correction adds `../evidence/P1-baseline/commands.log`, `REPORT.md` and `replay/` with fresh, dated executions, exact commands, working directories, tool versions and actual subprocess exit codes. Historical logs remain unchanged; unavailable historical exit codes are not inferred or reconstructed. See the replay report for current results and limitations.

```text
git worktree add -b impl/p0-baseline .worktrees/impl-p0-baseline origin/main
curl go1.25.5.linux-amd64.tar.gz && sha256sum -c   (expected from go.dev/dl?mode=json)
curl postgresql-16.16.tar.bz2{,.sha256} && sha256sum -c && ./configure --prefix=… --without-readline --without-icu && make && make install
npm install --prefix .toolchains/pnpm pnpm@9.12.0
uv python install 3.11 3.12
uv venv --python 3.11; uv pip install -e <same packages as each CI workflow>
python packages/workflo-schema/scripts/export_schemas.py --check
python -m pytest … (per table in §3) --junitxml=…
go test -race -count=1 -json ./... ; gofmt -l cmd internal ; go vet ./... ; GOOS=… CGO_ENABLED=0 go build -trimpath
initdb; pg_ctl start (127.0.0.1:55432); roles workflo_owner / workflo_runtime (NOSUPERUSER NOBYPASSRLS)
python -m app.db.bootstrap_schema (as owner); GRANT DML to runtime
pytest tests/test_postgres_rls_integration.py (WORKFLO_TEST_POSTGRES_URL=runtime DSN)
psql -U workflo_runtime -f sql-isolation-probe*.sql
```
