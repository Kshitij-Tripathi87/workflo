# Pilot decision log and implementation status

Baseline: `8a21d4b9bd089bbfafc752b4e14d1561e827f473`, branch
`arena/9f4e3d51-workflo`. Owner-directed autonomous pilot instructions were
reviewed from PR #74 at `1bc3569aeafaae1b34fdbc9267f184e788194bfd`; that PR
was not merged into this branch. Statuses below do not assert release readiness.

## Decisions

- **PILOT-001 — Native CLI foundation.** Start the ADR-0024 Go client alongside
  the Python CLI. This first increment is deliberately limited to help, version
  and an unassessed doctor report. Unsupported commands fail with configuration
  error 5, the existing Python CLI's configuration-error code. No V1 API or
  receipt semantics are changed.
- **PILOT-002 — Fail-closed readiness.** `doctor` reports both client and runner
  as `NOT_ASSESSED`. The presence of `/dev/kvm` alone would not establish strict
  runner eligibility; artifact identity, enforcement and teardown must be tested.
- **PILOT-003 — Local toolchain provenance.** For local development in this
  environment, Go 1.25.5 came from the third-party PyPI `go-bin` wheel, not an
  independently authenticated official Go distribution. Its PyPI wheel SHA-256
  is `5eea472c626eb8ea902c4cbad0edf2b3e09e80d03357f166867ea81e8e049c06`.
  This is not production release provenance. CI uses `actions/setup-go`; release
  toolchains and artifacts still need independent provenance verification.

## Local results

- `python packages/workflo-schema/scripts/export_schemas.py --check`: 24 schemas
  current, exit 0.
- `python -m pytest -q packages/workflo-schema/tests`: 312 passed, 3 warnings,
  exit 0.
- `python -m pytest tests/ -q --timeout=120` in `apps/workflo-cli`: 148 passed,
  1 warning, exit 0.
- `python -m pytest -q worker/tests`: 134 passed, 3 skipped, exit 0. The skipped
  tests do not prove KVM boot or Gate B.
- `python -m pytest -q` in `apps/control-plane`: 185 passed, 1 skipped,
  2 warnings, exit 0; PostgreSQL RLS was not exercised.
- `python -m pytest -q apps/worker-engine/tests`: 204 passed, exit 0;
  `python -m pytest -q packages/sandbox-runtime/tests/test_gateway_smoke.py`:
  2 passed, exit 0.
- `go test -race -count=1 -v ./...` in `apps/workflo-cli-go`: 5 passed, exit 0.
  `go vet ./...` and formatting check passed. CGO-disabled cross-builds succeeded
  for Linux amd64, macOS arm64 and Windows amd64; the Linux binary had no ELF
  interpreter header. These are local development checks, not platform install
  acceptance, receipt or isolation evidence.
- Environment: Linux x86_64, no `/dev/kvm`, Firecracker, jailer or PostgreSQL
  client observed. Real KVM, artifact integrity, PostgreSQL RLS, runner
  dispatch and offline MicroVM receipt acceptance remain **BLOCKED/NOT RUN**.
- Provider billing and actual model usage are not available to this environment;
  the $6.75 working ceiling and $0.75 reserve cannot be independently reconciled
  here. No additional paid model API calls were initiated by the implementation.

## Next

Implement and test a versioned CLI/API contract, safe client configuration and
transport, authentication, idempotent admission and the customer-runner bridge.
Native run and verification must stay explicitly unavailable until implemented.
Real KVM remains mandatory; no development runtime may stand in for it.

## PILOT-004 — Offline native run preview (2026-11-30)

Base: `75fab21364a452965316ffd4b398c6a5a2a278f1` on
`arena/b7676bd0-workflo`. The scope of this increment is
`apps/workflo-cli-go/**` and this log; the Python CLI, APIs, contracts, runner,
policy and receipt implementations are unchanged.

The native client accepts only an offline `run --dry-run --test` syntax preview
with a GitHub HTTPS URL and a nonzero, full 40-character lowercase SHA. It does
not execute Git or any project commands, make network calls, submit to an API,
validate repository permissions or commit existence, select an approved test
profile, validate policy, authorize a runner or create a sandbox. The preview
reports these limitations explicitly. No API, lifecycle or canonical schema
contract is implied by the local output. All non-dry-run and unsupported options
fail closed. Proposed ADR status remains unchanged.

Local results at this increment:

- `go test -race -count=1 -v ./...` in `apps/workflo-cli-go`: 9 named tests,
  14 negative-input subcases and 3 fuzz seeds passed; exit 0.
- `go vet ./...` and `gofmt` check: exit 0.
- `GOMAXPROCS=2 go test ./internal/cli -run '^$' -fuzz
  '^FuzzDryRunNeverEchoesInvalidArguments$' -fuzztime=10s -parallel=2`:
  9,556 executions in the final run, exit 0. This is a bounded local fuzz run,
  not comprehensive security acceptance.
- CGO-disabled Linux amd64, macOS arm64 and Windows amd64 cross-builds passed;
  Linux ELF contained no interpreter header. Cross-compilation is not an install
  or execution test on those platforms.
- Linux binary smoke test ran in an empty temporary directory with `PATH` set
  to a nonexistent location; preview statuses and redacted rejection of a
  synthetic credential-bearing URL were checked, exit 0.
- No `/dev/kvm`, Firecracker or PostgreSQL client detected locally; real KVM,
  real sandbox execution, BYOK hosted privacy, production PostgreSQL/RLS and
  independent receipt acceptance are **BLOCKED/NOT RUN**. No provider call was
  made. This is not a complete CLI, enterprise acceptance or a released pilot.
- Local Go 1.25.5 was again installed from the third-party `go-bin` wheel with
  SHA-256 matching PILOT-003. Its provenance is not an official release proof.
  Billing/actual model usage cannot be reconciled here; no additional paid
  model API call was initiated.

## PILOT-005 — Explicit control-plane connectivity check (2026-11-30)

Base for this increment: `cb71fda` on `arena/b7676bd0-workflo`. Scope:
`apps/workflo-cli-go/**`, `.github/workflows/native-cli.yml` and this log.
No Python API, existing Python CLI, schema, runner or receipt semantics changed.

The native `doctor --control-plane <origin>` optionally checks the existing,
unauthenticated `/v1/health` endpoint. It is not an authentication, admission,
run capability, strict runner or isolation assessment. Configuration/credential
and runner status remain `NOT_ASSESSED`, including after a successful probe. The
command does not automatically connect or transmit credentials. Origins cannot
contain userinfo, a query, fragment or path prefix. HTTPS certificate validation
is mandatory; HTTP is accepted only for a numeric loopback address and with the
explicit `--allow-insecure-loopback` development flag. The probe uses no ambient
proxy, follows no redirects, caps response size, times out and reports generic
errors without echoing endpoints or server content. It does not alter V1.

Validation evidence:
- `go test -race -count=1 ./...`: 21 named tests/fuzz tests and 33
  subtests/seeds passed, exit 0; `go vet ./...` passed, exit 0. Tests
  exercise malformed origins, userinfo, query strings, wrong/malformed/oversized
  responses, redirection, untrusted TLS and cancellation; a 15-worker/45-request
  local concurrency check also passed. These are test conditions, not a product
  security or scale certification.
- `python tests/integration_health.py /tmp/workflo-cli-integration`: passed,
  45 concurrent native CLI health probes to the real FastAPI app over local
  loopback, using synthetic settings and no application lifespan; the app's
  runner and authentication were not exercised. CI runs this integration check.
- `python -m pytest -q tests/test_health.py` in `apps/control-plane`:
  2 passed, 1 warning, exit 0. Python integration script passes `ruff check`.
- Linux amd64, macOS arm64 and Windows amd64 cross-builds passed; these do not
  establish installation or execution on macOS/Windows.
- Real Firecracker/KVM, PostgreSQL RLS, auth, run admission, provider privacy,
  evidence and receipt acceptance remain **BLOCKED/NOT RUN**. `AVAILABLE`
  means only the expected health response, not readiness or isolation proof.

## PILOT-006 — Worker admission fail-closed hardening (2026-11-30)

Base: `3e0111da40c28004666193c4de7070d266c3a06e` on
`arena/454f311d-workflo`. Scope: worker admission, sandbox-manager preflight,
related worker tests, and this status log. No API/schema/CLI contract changed.

- Version comparison now requires complete release tokens, and executable paths
  must match the configured absolute pins. Both the capability report and the
  pinned image allowlist must map each assignment digest to its exact absolute
  image path. These are configuration checks, **not** cryptographic binary or
  image verification; they cannot prevent artifact replacement or TOCTOU.
- The manager refuses a missing network applier and checks guest transports
  before applying network state. A failed scratch allocation attempts network
  removal and reports failure, but partial scratch residue is not independently
  accounted for. Apply errors may also leave partial network state. These still
  require a transactional lifecycle and host-side recovery/quarantine.
- Strict signed-assignment mode now rejects even a nonempty signature, because
  this provisioning path has no trusted signature verifier. This is an
  intentional availability restriction, not an implementation of signed
  admission. `require_signed_assignment=False` remains a development/testing
  bypass; it must not be used for customer runs.
- Corrected the gated KVM test's image map to use the canonical `sha256:`
  digest keys; its self-supplied pins are not release provenance.

Validation:
- `.venv/bin/pytest -q worker/tests`: 143 passed, 3 skipped, exit 0.
  Fakes do not establish real isolation or network enforcement.
- `.venv/bin/pytest -q packages/workflo-schema/tests`: initial run had 306
  passed and 6 failed due to missing `sandbox-isolation`; after installing it,
  312 passed, 3 warnings, exit 0. Local dependencies were not lockfile-pinned.
- Focused admission/manager suite repeated three times: 40 passed each run,
  exit 0. `git diff --check`: exit 0. No model/provider API calls were made.
- Real KVM boot, immutable signed artifact checks, secure assignment
  authentication, durable admission, atomic capacity and rollback, independent
  teardown and offline receipt acceptance remain **NOT PROVEN**. In particular,
  merely wiring an injected applier does not prove it enforced isolation.

## PILOT-007 — Owner approval: single implementer, plan, setup (2026-11-30)

Owner decisions (checkpoint C0):

- **Implementation ownership:** the Codex CLI agent described in
  `docs/pilot/EXECUTION-RUNBOOK.md` is the single implementation agent (all
  production code, tests, fixes, evidence). This supersedes the DeepSeek
  assignment (local AGENTS.md) and the Sonnet assignment (agent-workspace
  runbooks). No second agent makes competing production-code changes.
- **Independent reviewer:** ChatGPT (GPT-6), review-only (sensitive diffs,
  test results, evidence). Self-review is never independent approval.
- **Installs approved:** Go, pnpm, PostgreSQL 16, Python 3.11/3.12 via uv,
  using repository-defined versions/lockfiles.
- **Nested virtualization:** not approved; `.wslconfig` unchanged.
- **Real KVM host:** tracked prerequisite (`docs/pilot/KVM-TEST-HOST-REQUIREMENTS.md`);
  Gate B and M1 remain BLOCKED until available.
- **Clean worktree:** approved; existing checkout preserved untouched.
- **Runbook correction:** "nine checkpoints, C0 to C8".
- Only setup and baseline-verification tasks are authorized until the next
  checkpoint (C1, then C2).

Documentation alignment (P0-02): AGENTS.md (outside the Turborepo-managed
block), `WORKFLO-PILOT-MASTER-CONTEXT.md`, the master plan and 32 historical
staffing documents under `docs/agent-workspace/`, `agent-workspace/` and
`docs/agent-workplans/README.md` now state or point to PILOT-007. Banners mark
model assignments historical; technical requirements remain in force.

## PILOT-008 — P1 baseline verification results (2026-12-01)

Base `639199678e403bde7e3060efcb563c3113f4e160`, worktree branch
`impl/p0-baseline`. Evidence: `docs/pilot/evidence/P1-baseline/` (SHA256SUMS).
Reports: `docs/pilot/baseline/`. Evidence class: MOCK_TESTED /
LOCAL_INTEGRATION_TESTED only. Not independently reviewed; not REAL_KVM.

- Toolchains: Go 1.25.5 (checksum OK), PostgreSQL 16.16 from source
  (checksum OK), pnpm 9.12.0, CPython 3.11.18/3.12.16 via uv 0.13.8.
- All reported counts reproduced exactly: schema export 24; schema 312
  passed; Python CLI 148; control plane 185 passed + 1 skipped; worker-engine
  204; gateway smoke 2; worker 143 passed + 3 KVM/nft skips; Go 21 tests + 33
  subtests, gofmt/vet clean, three CGO-free cross-builds.
- Sandbox note: local sockets are blocked in the agent sandbox; socket-using
  suites were rerun with sockets permitted (same commands).
- **RLS:** real PostgreSQL (non-owner, NOSUPERUSER, NOBYPASSRLS runtime role):
  SQL-level isolation holds on all 7 RLS tables. The repository RLS test
  **fails** (stale policy count 8→9) and is **never run in CI**; a diagnostic
  run exposed **BL-02**: `ApiKeyService.create_key` commit-then-refresh loses
  tenant context, so API-key creation fails under production FORCE RLS.
- **Security spot-check:** SEC-01 (High) OAuth refresh scans all tokens with
  PBKDF2-100k each (unauthenticated DoS); SEC-02 OAuth path stores token
  hashes unsealed; SEC-03 no refresh-reuse family revocation; SEC-05 guards
  depend on `ENVIRONMENT` value; SEC-04 eight tables without RLS.
- TypeScript: `pnpm check` exit 0 and dashboard lint/build pass, **but CI-09
  (High) false-green confirmed**: vitest failures exit 0 in `@workflo/db`,
  `events` and `executor` (embedded-postgres global setup); one executor
  adversarial test failed in the run and passed on rerun (flaky).
- CI audit: both `continue-on-error` uses are compensated; Postgres RLS gate
  missing; no dependency/secret/SBOM scanning; one unpinned action.
- Script audit: `scripts/baseline.sh` is a placeholder; master plan wording
  for `provision_firecracker.sh` (already SHA-pinned) and
  `build_runtime_image.sh` (bwrap image) corrected.
- Draft interface definitions for C2: `docs/pilot/contracts/M1-INTERFACE-DRAFT.md`
  (not approved; nothing consumes it).
- BLOCKED here: dev golden runs (need root/bwrap privileges), real KVM.
- No production code changed. Fixes await task contracts after C1.

## PILOT-009 — C1 review corrections (2026-12-01)

Independent review (ChatGPT GPT-6) of `697a246` requested corrections before C1.
Documentation and evidence only; no production code changed.

1. **Evidence packaging:** 21 of 37 manifest entries were missing on GitHub
   because the repository `.gitignore` ignores `*.log`. Added a scoped
   `docs/pilot/evidence/.gitignore` (`!*.log`), re-scanned the 21 logs for
   secrets/personal paths (clean), and verified `sha256sum -c SHA256SUMS`
   (37/37 OK). All 37 files are now tracked.
2. **P1-10:** added `docs/pilot/baseline/DISPOSITION.md` (proposed
   KEEP/HARDEN/REWRITE/FREEZE/NEW/NO-TOUCH per component, workflow and
   script, with reasons, dependents and phase implications).
3. **Install authorization:** runbook S1 now limits approved installs to Go,
   pnpm, PostgreSQL 16 and Python 3.11/3.12 via uv. Firecracker/jailer moved
   to P8.1 pending separate host-specific approval. Nested virtualization
   remains unapproved.
4. **Plan sync:** master plan §16 and runbook §7 reflect completed P0/P1
   work; P0-03 marked committed with PR/review outstanding; next deliverable
   is C1.
5. **Interface draft (C2 completeness):** added §3a reuse of `/v1/auth/*`
   device-flow endpoints (no new auth surface), §6.0 operator enrollment-token
   issuance, §6.1 explicit runner-auth alternatives (mTLS vs signed request
   tokens) without selecting one.

Reviewer source-confirmed BL-02, SEC-01, SEC-02 and SEC-05 (source-level, not
security acceptance). GitHub reported no Actions runs for the branch push;
CI verification is not established by the push. C1 remains open.

## PILOT-010 — Conditional C1 disposition decisions and evidence correction (2026-12-01)

The owner accepted the proposed component dispositions and foundation-first
ordering, with two explicit classifications: `apps/agent-cli` is a historical
Workflo prototype under FREEZE (existing tests/CI maintained; no second canonical
CLI), and `packages/workflo-datahub` is an adjacent DataHub/Cortex integration
under NO-TOUCH (preserve files; no pilot work, movement or deletion). Retirement
or ownership changes require separate decisions.

The remaining C1 command/exit-code evidence correction is documented in
`docs/pilot/evidence/P1-baseline/REPORT.md` and `commands.log`, with fresh replay
outputs rather than inferred historical exit codes. The replay reproduces
CI-09's Vitest false green and the real-PostgreSQL policy-count/API-key failures.
Setup failures are retained, not hidden. No production implementation is changed.

Documentation PR #98 already targets `main` from `impl/p0-baseline`; it is not
merged. Applicable PR CI results for the correction are recorded on the PR.
The original checkout and its local AGENTS.md remain preserved; only the clean
branch worktree governs this task. Reconciliation with `main` waits until the
documentation PR is merged and a controlled update is authorized.

Final C1 baseline/evidence acceptance is **PENDING**, separate from the accepted
component dispositions. No P3 or P5 production implementation is authorized.
C2 architecture/contract ratification and Tier 3 approvals remain outstanding;
real-KVM acceptance remains blocked pending an authorized host.

## PILOT-011 — Independent C1 acceptance and next-stage boundaries (2026-12-02)

The independent reviewer explicitly **ACCEPTED C1 at
`2deb9469de97fcbc67a2da6547bbd5e13190c65c`**, limited to the baseline and its
documented findings: 121/121 committed artifacts verified; 37 historical
artifacts preserved; three commits ahead and zero behind main; five applicable
workflows and twelve jobs passed; no production source changes.

The reviewer recommends P3 foundation repair alongside P2/C2 reconciliation,
but explicitly distinguishes that recommendation from product-owner authority.
**Product-owner P3/P2 execution authorization remains PENDING until separately
confirmed and recorded.** Preparing task contracts does not start implementation.
This records independent-review acceptance, not a fabricated owner decision.

Mandatory boundaries for the proposed next stage:

- P3 is foundation-only: CI-09, PostgreSQL CI infrastructure, dependency/secret
  scanning, SBOMs, scripts, build reliability and toolchain provenance.
- P2 reconciles ADR-0015–0020, API/runner/CLI contracts and fixtures. Drafting does
  not ratify an ADR, select an unsettled contract or approve donor integration.
- **BL-02 belongs to P5.7**, not P3 or executable task 4. Its implementation
  requires C2 ratification, specific written C3 owner authorization, then
  independent review. P5 is not authorized.
- P3.5 must expose the real PostgreSQL failure. No skip, xfail, authentication
  substitution, RLS disablement, continue-on-error or equivalent suppression
  may convert it to green. P3 cannot be declared fully green while BL-02 remains.
- Donor-PR integration requires separate approval. One production implementer
  remains the operating model; parallel tracks do not authorize competing writers.
- The Go provenance discrepancy remains an open follow-up: historical PILOT-003/
  004 used the third-party go-bin wheel; the later baseline reports an official
  checksum-verified distribution. Do not retroactively promote either claim into
  production/release provenance without artifact-specific evidence.
- The reviewer-reported compatible-mode cgroup attachment failure remains an
  explicit follow-up, not independently reproduced or repaired by this record.
  It is not successful enforcement or production assurance.

No production security, real-KVM, M1, release, merge, deployment or original-
checkout reconciliation acceptance is implied. PR #98 remains unmerged unless
the owner separately instructs otherwise. The original checkout and its local
AGENTS.md remain untouched. Next-stage drafts: `NEXT-STAGE-CONTRACTS.md`.

## PILOT-012 — Product-owner execution authorization (2026-12-02)

Following the explicit owner-authorization request, the product owner instructed
the implementation agent: "do it then, implement it". This authorizes foundation-
only P3 and P2/C2 contract reconciliation, with the exclusions already stated.
C1's accepted baseline remains `2deb946`; no higher acceptance is implied.

P3 begins with CI-09 on `impl/p3-ci09`, frozen base
`221d7131fd0a5917b70a6dceb1130debc32703cd`. Task contracts and actual evidence
govern each subsequent slice. One active implementation writer remains in force.
BL-02 is P5.7 and remains blocked pending C2 ratification and specific written
C3 owner authorization plus independent review. P3.5 must expose its failure;
overall P3 is not fully green while it remains. P5, donor integration, merges,
releases, KVM installation and original-checkout reconciliation are not authorized.

## PILOT-013 — CI-09 local verification (2026-12-02)

Task #99, branch `impl/p3-ci09`, base `221d713`. The three TS database test
setups now keep embedded-postgres and its fixed-zero exit hook in a child
process. Vitest retains its own exit status; child startup/setup/cleanup errors
propagate. Two explicit shared-helper cache inputs prevent stale Turbo results,
and the existing CI workspace job runs the regression harness without weakening
any prior gate.

Actual local evidence in `evidence/P3-CI09/`: before repair, direct deliberate
failures in db/events/executor and root `pnpm check` all exited 0. After repair,
all four exit 1 and reach the intended failing assertion. Fifteen real-process
exit/cleanup cases pass, including cleanup-permission errors after a passing
test. Positive suites: db 27, events 26, executor 15 passed; root check exits 0.
Helper-only cache changes invalidate the hash and restoring bytes restores it.
Final cleanup and original-checkout preservation audits exit 0; all 1,225 status
entries and original status/diff digests are preserved.

Status: **LOCAL_INTEGRATION_TESTED; CI and independent acceptance pending**.
This is not production security, KVM, M1 or release acceptance. P3 is not complete:
P3.5 must expose BL-02, whose P5.7 implementation remains blocked by C2 plus
specific written C3 authorization and independent review. P2/C2 reconciliation,
scans/SBOMs, scripts/provenance and compatible-mode cgroup follow-ups remain open.

## C2-08 / D-AUTH-1 — Native OAuth route decision (2026-12-04)

The owner selected the existing `/oauth/*` routes for the M1 native CLI. This
supersedes the earlier C2-08 proposal to switch the native client to `/v1/auth/*`.
The [M1 interface draft](contracts/M1-INTERFACE-DRAFT.md#3a-authentication-endpoints-reuse-no-new-auth-surface-in-m1)
now records the device exchange, refresh and revoke forms, `workflo_cli` client
ID, OS vault behavior, and local-only `auth status`.

Verification used base `2ff95ee7ccaf18700d67bdaa6f59f1ca29f13402` and the
`docs/m1-native-oauth-contract` branch. The task changes pilot documentation.

| Check | Local result |
|---|---|
| Control plane `python -m pytest -q -ra` from `apps/control-plane` | 185 passed, 1 skipped. The skipped real-PostgreSQL RLS case requires `WORKFLO_TEST_POSTGRES_URL`. |
| Frozen V1 API `python -m pytest -q packages/workflo-schema/tests/test_api.py` | 75 passed. |
| Additional FastAPI OAuth checks | 5 passed. Verified route methods and form fields, V1 route presence, approved scopes and client binding, denied and expired device codes, refresh rotation and revocation. |
| Native Go CLI `go test -count=1 -json ./...` and `go vet ./...` from `apps/workflo-cli-go` | 41 top-level tests passed, and vet passed. Windows Go 1.25.5, with the race detector disabled locally. |
| Additional native Go OAuth checks with a mocked vault | 2 passed. Verified revocation after a vault failure and local credential removal when server revocation fails. |

The `/v2` user routes are still draft contracts. Their bearer authorization,
project isolation and route scopes cannot be exercised against this checkout.
D-AUTH-2 remains open for those requirements, and the broader C2 draft retains
its existing ratification status.

## D-AUTH-2 — M1 `/v2` authorization contract (2026-12-04)

The [M1 contract §3b](contracts/M1-INTERFACE-DRAFT.md#3b-d-auth-2--m1-user-and-operator-authorization) records the authorized D-AUTH-2 design work. It defines the scopes for 11 user and operator routes, explicit operator consent and live owner checks, audience- and session-bound bearer authorization, a 15-minute access lifetime and 30-day absolute refresh limit, and per-transaction project binding. The [acceptance matrix](contracts/D-AUTH-2-ACCEPTANCE.md) defines the live checks to run when the router is available. This decision closes the D-AUTH-2 contract item. The broader C2 draft remains pending.

Verification used base `2962728d2a786aa75998318914b0dd85e5aa14f1` on `docs/m1-v2-authorization`.

| Check | Result |
|---|---|
| `python -m pytest -q tests/test_auth.py tests/test_audit.py tests/test_identity_binding.py tests/test_key_provisioning.py` from the control plane | 39 passed. Existing V1 scope enforcement, application project boundaries, device binding and key provisioning. |
| Supplemental OAuth and contract checks | 9 passed. Scope and revocation checks for the existing OAuth surface, complete 11-route matrix, and live OpenAPI confirmation that `/v2` routes are absent. Two diagnostic observations identify the token blockers below. |
| `go test -count=1 ./...` from the native CLI | 41 top-level tests passed on Windows Go 1.25.5. |
| PostgreSQL 16.16 with the checked-in schema and a non-owner, non-superuser, non-BYPASSRLS role | 5 direct checks passed. Both tenants could see only their own runs and artifacts, foreign updates/deletes/inserts were denied, and transaction-local context cleared on the reused connection. The disposable database was removed. |
| `python -m pytest -q tests/test_postgres_rls_integration.py` on the same PostgreSQL instance | 1 failed. The test expects eight policies and found nine. A separate service probe reproduced BL-02: `ApiKeyService.create_key` committed then failed to refresh its row under forced RLS. |

**Implementation blockers.** The current control plane does not mount an M1 `/v2` router. Its existing device endpoint advertises 900 seconds while the JWT was signed for 3,600 seconds in local configuration. The existing bearer verifier accepted the signed token after its stored expiry. Browser and device grants issued to the same user with the same scopes in the same second also produced the same JWT. Revoking the device grant left the token usable through the browser grant. Audience and unique token ID binding, stored-expiry enforcement, and grant-family revocation therefore require implementation before AUTH-02, AUTH-03 and AUTH-12 can pass against `/v2`. P5.7/BL-02 retains its separate authorization and review requirements.

## D-AUTH-2 — Live authorization implementation (2026-12-04)

Base `c8678cd` on `impl/m1-v2-authorization`. The control plane now mounts all 11 user and operator authorization checks in the M1 contract. `/v2/me` and `/v2/projects` serve the authenticated personal project. Run lookup uses the bound project in both the SQL predicate and the transaction-local RLS context. Operator scopes require explicit browser consent and a current personal-project owner check.

Native device access JWTs use the `workflo-v2` audience, a unique ID bound to the persisted grant, and a signed 900-second lifetime. The bearer verifier also enforces stored expiry and rejects ambiguous pre-change JWTs. Native refresh rotates under a PostgreSQL family lock, retains the original 30-day deadline, and revokes the family on replay. The existing OAuth and V1 paths and token form/response fields remain available. Native rotation and revocation also apply when the same grant is used through the V1 compatibility endpoints.

Before running this code against an existing PostgreSQL deployment, run `python -m app.db.bootstrap_schema` from `apps/control-plane` with the schema-owner connection. Grant the runtime role `SELECT, INSERT` on `native_device_codes` and `SELECT, INSERT, UPDATE` on `native_oauth_grants`, where `UPDATE` permits PostgreSQL row locks. Bootstrap creates the two tables and widens the existing `users.password_hash` column to hold sealed Argon2 values. PostgreSQL exposed the old `VARCHAR(128)` limit during encrypted signup. V1 signup and login now bind the appropriate RLS context before workspace operations. A fresh native device login is needed to obtain a `/v2`-audience token.

| Check | Result |
|---|---|
| `python -m pytest -q tests/test_v2_authorization_postgres.py` on PostgreSQL 16.16 | 4 passed with a non-owner, non-superuser, non-BYPASSRLS runtime role. Covered 11 missing-scope denials, two-project isolation, scope intersection, operator consent and owner changes, stored expiry, concurrent refresh replay, family revocation, and V1 compatibility. The disposable container was removed. |
| Full control-plane suite with SQLite | 185 passed. Its five PostgreSQL-only tests were run separately against PostgreSQL. |
| Frozen V1 schema examples `python -m pytest -q packages/workflo-schema/tests/test_api.py` | 75 passed. |
| Native CLI `go test -count=1 ./...` and `go vet ./...` | Passed on Windows Go 1.25.5. |
| Existing PostgreSQL RLS integration test | Failed on its existing policy-count assertion, which expects eight policies and finds nine. BL-02 remains a separate API-key service repair. |

**Remaining integration.** Run admission, cancellation, receipt and evidence handlers require the strict M1 services. Operator enrollment and runner revocation require the runner registry. The protected routes return `503 SERVICE_UNAVAILABLE` when the required service is absent. Foreign project and scoped run lookups return `404` where the backing resource can be checked. The authorization tests cover those boundaries and leave full M1 dispatch, resource operations and acceptance open.

## P6 — Strict M1 run admission (2026-12-04)

Base `4a7127a` on the organization implementation branch. `POST /v2/runs` now validates a structured request, a full immutable GitHub SHA, project binding, and a required idempotency key. A trusted strict authority must approve the exact source/commit, profile/image, policy and selected runner before admission. PostgreSQL commits the run, initial `ADMITTED` attempt, strict dispatch intent and audit event together. The idempotency key is stored as a digest and scoped by authenticated project and actor. `GET /v2/runs/{id}` reads admitted records from the project-scoped strict store.

Run the existing PostgreSQL schema bootstrap as the schema owner to create `m1_runs`, `m1_run_attempts` and `m1_dispatch_intents` with forced project RLS. Grant the non-owner API runtime role `SELECT, INSERT` on the three tables. The strict intent store is separate from the V1 outbox. The compatibility dispatcher cannot claim a strict intent.

| Check | Result |
|---|---|
| M1 admission and authorization suites on PostgreSQL 16.16 | 7 passed under a non-owner, non-superuser, non-BYPASSRLS runtime role. Verified atomic rollback, concurrent idempotency, replay conflict, scope, cross-project isolation, policy/resource rejection, safe dependency failure and V1 outbox separation. |
| Full control-plane suite with SQLite | 185 passed. Eight PostgreSQL-only tests ran separately on PostgreSQL. |
| Existing PostgreSQL RLS integration test | Failed on the existing assertion expecting eight policies where the legacy guard reports nine. The separate BL-02 API-key service repair remains outside this change. |

**Blocker.** The checked-in control plane has no authenticated M1 runner registry/claim service and no deployed source, policy and runner approval provider. The default app returns `503` for new strict submissions. PostgreSQL positive cases use explicitly configured synthetic approvals and exercise real persistence and isolation. Real runner claims, signed assignments, Firecracker/KVM execution, cancellation, and receipt/evidence delivery still require their corresponding integration work.

## P6/P7 — Trusted approval and authenticated claims (2026-12-04)

Base `c248983` on the organization implementation branch. The opt-in approval authority checks the operator's project repository allowlist, frozen policy bundle, profile/image pin, capacity, quota and registered runner liveness. It verifies the requested SHA through the fixed GitHub REST origin and does not follow redirects. The claim endpoint authenticates a short-lived, method/path-bound Ed25519 JWS, consumes its nonce under project RLS, and atomically issues one signed assignment and lease for the runner's own intent. A runner with an unresolved lease cannot claim another attempt. Expiry does not silently reassign work.

Set `M1_TRUST_CONFIG_PATH` to a read-only deployment manifest and `M1_ASSIGNMENT_KEY_PATH` to a separately mounted Ed25519 private PEM. `M1_GITHUB_TOKEN` is an optional read-only GitHub credential supplied by the deployment secret store. Keep these files and values outside Git. The manifest contains `projects` keyed by project ID (`repositories`, `profile`, `policy_bundle`, `image_digest`, optional `max_pending_runs`) and `runners` keyed by runner ID (`project_id`, optional `pool_id`, `public_key_hex`, `image_digest`, `capacity`, `verified_until`). The public runner key is the 32-byte Ed25519 key in hex. `verified_until` is an operator-verified eligibility deadline with a UTC offset. Use the existing typed policy bundle and four resource fields from the M1 contract. Bootstrap new tables as the schema owner. Grant the API runtime `SELECT, INSERT, UPDATE` on `m1_runner_presence`, `SELECT, INSERT, DELETE` on `m1_runner_nonces`, `SELECT, INSERT` on `m1_runner_leases`, and `UPDATE` on `m1_dispatch_intents` for row locks.

| Check | Result |
|---|---|
| Runner claim, admission and M1 authorization suites on PostgreSQL 16.16 | 10 passed under the non-owner runtime role. Covered signed presence, live eligibility, scope, cross-project claims, nonce replay, key removal, quota, exclusive leases, expired-lease fencing, signature verification, source denial, and fail-closed redirects. |
| Full control-plane suite with SQLite | 185 passed. Eleven PostgreSQL-only cases ran separately on PostgreSQL. |
| GitHub SHA verifier | Passed against a public Workflo commit through GitHub's REST API, without credentials. |
| Existing PostgreSQL RLS integration test | Failed on the existing eight-versus-nine policy-count assertion. |

**Remaining integration.** The real deployment still needs the trust manifest and assignment signer provisioned. The legacy Firecracker manager requires its own signed-assignment verification integration. Worker polling, assignment verification, lease heartbeat, completion, teardown, and controlled recovery remain open. This status does not establish a real KVM execution or permit automatic reuse of an expired lease.

## P7/P8 — Signed worker assignment and lease lifecycle (2026-12-04)

The worker polls over HTTPS, verifies the signed assignment against pinned Ed25519 public keys, and confirms the project, runner, exact source SHA, policy, image and lease before provisioning. The Firecracker adapter binds the assignment to local kernel and rootfs pins. Provisioning checks lease ownership before starting the VM and delivering the guest capability. While the guest workload runs, the worker renews the lease and requests teardown if it loses authority. It submits completion after host cleanup when the lease still permits it. The server stores the worker report under forced project RLS and permits retries of the same report with a fresh signed request nonce.

Bootstrap `m1_worker_progress` as the schema owner with the existing RLS script. Add `SELECT, INSERT, UPDATE` on `m1_worker_progress` and `UPDATE` on `m1_runner_leases` and `m1_run_attempts` to the existing non-owner runtime grants. Install the worker package in the PostgreSQL test environment to exercise the signed client against the control plane.

| Verification | Result |
|---|---|
| PostgreSQL 16.16 integration under the non-owner runtime role | 14 passed. Covered assignment-to-completion handoff, scope and project isolation, body and sequence binding, expiration, revocation, replay, and V1 API-key RLS. V1 key creation now refreshes the row within its tenant-scoped transaction. |
| Linux worker suite | 149 passed, including fail-closed handling of a late renewal response. Three KVM tests skipped because `/dev/kvm` was absent. |

**Remaining integration.** A deployment needs a trusted guest adapter that delivers the pinned repository source and runs the approved tests. The existing guest probe runs a fixed workload. A KVM host is required to verify real boot, isolation and cleanup. The worker reports await independent evidence and teardown verification and receipt issuance. The runner slot stays fenced until controlled recovery is available.

## P8.7 — Pinned source and pytest guest adapter (2026-12-04)

The M1 executor stages the signed commit from a bare mirror scoped by project and repository, and attaches its current Git tree as a read-only drive. The guest verifies the drive digest and exact commit before materializing source and running the pinned pytest profile. V1 guest probes retain their existing capability and workload. The M1 host records the guest's bounded result after teardown as a worker observation.

Provision `PinnedRepositoryAdapter` with an operator-controlled `(project_id, repository)` to bare Git mirror map and a staging directory on the jailer's filesystem. The bare mirrors need to contain the approved commit and its tree, and GitHub credentials stay with the separate host acquisition workflow. The ready guest image needs Git, pinned Python and pytest, a writable workspace and its read-only source drive at `/dev/vdc`. The real KVM test uses `WORKFLO_M1_PINNED_ROOTFS_READY=1` with the slice kernel/rootfs files, expected `WORKFLO_M1_KERNEL_SHA256` and `WORKFLO_M1_ROOTFS_SHA256` digest pins, and an optional short `WORKFLO_M1_KVM_WORK_DIR` on the artifacts' filesystem.

| Verification | Result |
|---|---|
| PostgreSQL 16.16 via the non-owner runtime role, `pytest -q tests/test_postgres_rls_integration.py tests/test_v2_authorization_postgres.py tests/test_m1_admission_postgres.py tests/test_m1_runner_claims_postgres.py` | Exit 0, 14 passed. |
| Linux worker with Git and Python 3.12, `python -m pytest -q -ra --tb=short` | Exit 0, 157 passed. The local protocol harness used the real Git object verifier and pytest subprocess. Four KVM checks skipped because `/dev/kvm` was unavailable. |

**Remaining integration.** Gate B requires an authorized Linux KVM host with the pinned, provisioned guest image and real Firecracker isolation controls. Automated GitHub mirror acquisition, guest image build provenance, independent evidence and teardown verification, receipt issuance and safe runner-slot recovery remain open.

## P4/P9 — Native live commands and verification reads (2026-12-05)

The Go CLI submits an exact GitHub commit to the signed-in project with an explicit policy, runner or pool, and idempotency key. It reads current run status, fetches worker evidence metadata, downloads the original published receipt envelope and verifies a v5 signature offline against a pinned Ed25519 public key. The OS vault continues to hold rotating credentials. Its process lock file holds no credentials.

The control plane reads observations from the project-scoped worker completion record. Optional read-only receipt publication uses an independent key, validates the signed run and runtime binding, and preserves the signed envelope bytes. A recorded worker completion alone leaves the receipt unavailable. The external verifier and signer, the complete evidence artifact bundle, full offline evidence validation, and real KVM acceptance remain open.

| Check | Result |
|---|---|
| Native `go test -count=1 ./...`, `go vet ./...`, and Linux amd64 `go build -mod=readonly ./...` | Passed. The three native test packages also passed in Linux. The CLI integration test exercised refresh rotation, live submission and status against an HTTP fixture, exact receipt download, and offline key verification. |
| PostgreSQL authorization, isolation, admission and worker publication integration | 14 passed. The receipt case also passed a final targeted rerun with rejection of the assignment signer. The publication fixture uses synthetic signed evidence. |
| Full control-plane suite with PostgreSQL enabled | 199 passed. |
| Linux worker suite | 157 passed. Four KVM checks skipped because `/dev/kvm` was unavailable. |

## P9 — Evidence bundles and isolated receipt publication (2026-12-05)

The worker records a canonical, metadata-only bundle through signed completion. The optional `M1Worker(evidence_spool=...)` directory receives a write-once `<run_id>.json` after PostgreSQL acknowledges that completion. The project-scoped worker-bundle endpoint can recover the same bytes if spool publication fails. Each bundle binds the guest manifest and output digests to project, attempt, source, policy, image and redacted worker teardown.

The separate `python -m sandbox_isolation.m1_signer` publisher pairs the worker bundle with a canonical `<run_id>.json` from an independently operated KVM observer. The observer signs `workflo-m1-kvm-observation-v1` followed by NUL and the canonical `observation` object. It signs only after measuring the actual KVM boundary, jailer, source, guest identity, egress, resource limits, and all eight teardown checks. The publisher verifies the observer signature and worker digest, builds the two-record evidence ledger, and invokes the configured signing adapter automatically. Pinned runner, assignment, observer, and receipt public keys must all be distinct.

Run the publisher once or use `--watch`. Supply separate `--worker-dir`, `--observer-dir`, and `--output-dir` paths, the pilot `--runner-id`, Ed25519 PEMs via `--runner-key`, `--assignment-key`, `--observer-key` and `--signer-key`, and `--provider kms` or `hsm`. `--sign-command` is an operator-owned absolute executable that signs the DSSE pre-authentication bytes from stdin and returns the 64 raw Ed25519 signature bytes on stdout. It holds or accesses the KMS/HSM credentials outside the worker and control plane. Mount the publisher output read-only at the API with the configured receipt and observer public keys. The publisher writes the verified evidence bundle before the receipt and refuses replacement with different bytes.

| Check | Result |
|---|---|
| Full control-plane suite with PostgreSQL enabled | 200 passed, including scoped bundle intake, observer forgery rejection, idempotent signing, project isolation and tamper rejection. |
| Native Go tests and `go vet` | Passed. The offline binary verified a Python-issued fixture receipt and independent observation, returned the verified QA findings status, and rejected a modified bundle. |
| Schema and sandbox-isolation suites | 312 and 87 passed respectively. Export check found 24 current schemas. |
| Linux worker suite | 157 passed, four skipped because `/dev/kvm` was unavailable. |

**Remaining integration.** No `/dev/kvm` was available in the test environment. The launch still needs an authorized KVM host and image, an independently operated host observer producing measured attestations, and the real KMS/HSM adapter. Synthetic observer and signing keys exercise the data and trust boundaries. The bundle verifies embedded metadata and commitments to test output; it carries no raw stdout or JUnit bytes.
