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

## PILOT-014 — P3.5 PostgreSQL infrastructure (2026-12-02)

Task #101, branch `impl/p3-postgres`, frozen base
`0670bbb85c39b3fb3092e8cd1f4fde3b2df2b6f3`. CI provisions the pinned official
PostgreSQL 16.16 image with separate non-superuser, non-BYPASSRLS owner/runtime
roles. Production bootstrap and FORCE RLS remain unchanged. CI without a test
database now fails instead of skipping; local optional runs may still skip.
The test asserts the nine actual policy identities rather than a stale count.

Local PostgreSQL integration: **185 passed, 1 failed, 0 skipped**, exit 1. The
failure is the existing BL-02 post-commit API-key refresh. Missing URL in CI and
unavailable configured database each fail. Lint passes after import/unused-binding
cleanup; the unavailable Linux Ruff attempt and warnings remain recorded.
Evidence: `evidence/P3.5/`. Exact-head GitHub CI inspection remains pending.

Status: **IMPLEMENTED_UNVERIFIED in GitHub CI; LOCAL_INTEGRATION_TESTED with a
known red gate**. P3 is not fully green. BL-02 remains P5.7, blocked by C2 and
specific written C3 authorization plus independent review. No production repair,
security acceptance, merge, donor integration or real-KVM assurance is implied.
CI09 PR #100 passed five workflows/twelve jobs at `0670bbb`; independent
acceptance remains outstanding. Original checkout and accepted evidence stay intact.

## PILOT-016 — foundation scanning/source inventory (2026-12-02)

Task #105, isolated `impl/p3-scans`, base `f17be77`. Adds independent pinned
secret/dependency/source-SBOM jobs; existing security gates and production/dependency
files are unchanged. Local actual-process regressions: three secret cases and four
dependency cases pass, zero skips. Real repository scans remain red: 17 redacted
pattern findings and 21 vulnerable package occurrences. No suppression or upgrade.
Three source inventories retain unresolved Python declarations and missing runtime/
image coverage explicitly; they are not release SBOMs. Evidence: `evidence/P3.6/`.
Status: **LOCAL_TOOL_TESTED, findings OPEN; CI/independent acceptance pending**.
P3 remains incomplete/red; BL-02 remains blocked in P5.7 pending C2 and specific
C3 approval. C2 packet is separately proposed in PR #104, not ratified. Go
provenance/frozen dependencies, scripts and cgroup follow-ups remain unfinished.

## PILOT-017 — scoped frozen CI setup and foundation commands (2026-12-02)

Task #107, branch `impl/p3-repro`, base `5804391`. Fourteen-project Linux
CPython3.11.18 CI kit uses hashed external wheels, retained P3.5 pins and pinned
build tools; repeat package inventory and final lock bytes match. Shared setup
serves control-plane, architecture and native CI. Meaningful Make/shell targets
replace placeholders, preserve failures and omit the legacy unfrozen npm lifecycle
hook. Fresh official Go1.25.5 archive/file/inventory verification covers 14,500
files; historical go-bin provenance is not retroactively accepted.

Evidence `evidence/P3-repro/`: Python/schema/Go checks pass; real PostgreSQL
remains 185 passed/one BL-02 failure. First TS result was cached; final-driver
fresh TS executes and fails the existing executor startup-readiness assertion
(14 passed/one failed). Prior scanner-head CI also has a daemon-readiness failure.
Both are OPEN, without assertion/timeout weakening or frozen-runtime patches.
Direct CI09 fifteen-case regressions pass. Source inventories/scan findings stay
qualified; local Node26 and existing CI Node22 are not claimed harmonized.

Status: **LOCAL_TESTED WITH KNOWN RED GATES; exact-head CI/independent acceptance
pending**. Overall P3 is incomplete. BL-02 remains P5.7 blocked by C2 and specific
C3 authorization. C2 packet #104 remains proposed; donor integration, P5, real KVM,
signing/release/merge and original-checkout reconciliation remain unauthorized.
