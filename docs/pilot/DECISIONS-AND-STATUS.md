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


## PILOT-007 — Current source reconciliation for the 24-day BYOC SaaS pilot (2026-11-30)

**Audited baseline:** `main` at `639199678e403bde7e3060efcb563c3113f4e160`.  
**Plan:** `docs/pilot/PILOT-24-DAY-IMPLEMENTATION-PLAN.md` (1–24 December 2026).  
**Evidence type:** remote source inspection and repository history; no local checkout or new local test run is claimed by this entry.

### Current source findings

- The committed tree now contains `apps/workflo-cli-go/`, including `go.mod`, `cmd/workflo`, a CLI package, `doctor`, and an offline `run --dry-run` preview. This supersedes the older 8a21d4b source note above that said no committed Go module existed.
- The Go CLI on main remains a development client. The run preview is syntax-only: it does not resolve/verify a remote ref, submit a run, create a sandbox or verify a receipt.
- Native OAuth device authentication is being developed in draft PR #78 (`pilot/native-go-auth-device-flow`). It is not included in the audited main baseline and must remain unmerged until the complete Go, control-plane integration, security and workflow checks pass. Even when accepted, device login alone does not implement run submission.
- `POST /v1/runs` in `apps/control-plane/app/api/v1/runs.py` still uses the API-key principal (`require_api_key`). Preserve this V1 contract; a user-authenticated CLI path needs an additive versioned API and explicit membership/project authorization.
- `apps/control-plane/app/services/dispatch_service.py::execute_payload` still calls `workflo_executor.SandboxExecutor`. The Firecracker host package under `worker/src/workflo_worker_host/` is not yet the strict dispatch target.
- The host admission path deliberately refuses signed assignments until a trusted assignment-signature verifier is configured. This is fail-closed behavior, not a functioning signed-assignment path. The latest host-hardening record also identifies that path/digest mapping is not cryptographic verification and partial network/scratch rollback still needs stronger lifecycle accounting.
- `apps/control-plane/app/db/models.py` has `Organization`, `Project` and `User`; the current `User` uses direct `org_id` and `project_id` foreign keys. There is no explicit multi-organization membership model in the audited source.
- `apps/control-plane/app/api/v1/orgs.py` has organization export/delete behavior, but no membership/role lifecycle. The RLS SQL and `set_tenant_context` are project-scoped; the previous status entry reports that real PostgreSQL RLS was not exercised in that environment.
- The previous PILOT-006 record reports worker unit/integration tests, but explicitly leaves real KVM boot, authenticated signed assignment, durable strict dispatch, independent teardown and offline MicroVM receipt acceptance unproven.

### Workstream status at this baseline

| Workstream | Status | What is required next |
|---|---|---|
| Go CLI foundation | IMPLEMENTED_UNVERIFIED / partial | Authenticated run lifecycle, exact remote SHA resolution, receipt verification |
| Native OAuth device login | IN_PROGRESS in draft PR #78 | Complete CI and independent review; then authenticated API client integration |
| User/org/project authorization | PARTIAL | Explicit memberships, role policy, migration/backfill, cross-org and project tests |
| PostgreSQL RLS | IMPLEMENTED / NOT_ACCEPTED | Non-owner PostgreSQL integration and connection-pool context tests |
| Run API and durable outbox | PARTIAL | Additive user-authenticated route; preserve V1; bind run to authorized project |
| Runner control plane | NOT_IMPLEMENTED as a complete path | Separate runner identity, enroll, claim, lease, heartbeat, fence, cancel, complete |
| Firecracker host | FOUNDATION / NOT_CONNECTED | Strict adapter, trusted assignment verification, actual artifact digest checks and recovery |
| Real KVM | BLOCKED / NOT_RUN in the prior environment | Authorized KVM host and repeatable real-VM evidence |
| Receipt/offline verification | COMPONENTS_EXIST / PILOT_PATH_NOT_PROVEN | Bind real host evidence and verify on a separate clean machine |
| Dashboard/SDK | DEFERRED | Implement only a minimal API-backed surface after the execution path is real |

### Decision

Use the 24-day plan as the active pilot schedule. Do not attempt a full Go host rewrite, broad AI QA feature set, billing system or feature-complete dashboard during this window. The first trusted pilot remains one organization with explicit membership, one authorized project, one pinned Python/pytest profile, one customer-owned Linux/KVM runner and one independently verified signed receipt.

A missing KVM host, trust anchor, source credential or PostgreSQL runtime role blocks only the gates that depend on it; it does not authorize substitution with Docker, namespaces, mocks or self-asserted evidence. The final state must be reported as PILOT_ACCEPTED, PILOT_BLOCKED_EXTERNAL, PILOT_INCOMPLETE_ENGINEERING or PILOT_REJECTED as defined by the 24-day plan.


## PILOT-008 — CLI stabilization and environment readiness (2026-11-30)

The next implementation increment is limited to the authenticated CLI-to-control-plane workflow: environment readiness, Go validation, membership migration, API authorization/idempotency and end-to-end CLI status. Runner and sandbox development are blocked until the CLI freeze checklist passes.

The detailed acceptance sequence is in docs/pilot/CLI-MILESTONE-ACCEPTANCE-PLAN.md. A Windows-first preflight script, scripts/dev/workflo-preflight.ps1, checks the repository identity, Go/gofmt PATH resolution, pinned toolchain, Python interpreter, optional GitHub CLI, Git remote access and optional control-plane health. It can add discovered existing Go directories to the current PowerShell process only; it never installs software or modifies persistent PATH.

Source reconciliation is mandatory. At the remote Go branch inspected for this decision, the native run operation is only an offline --dry-run syntax preview; authenticated submission/status implementation reported from a local checkout must be pushed or otherwise supplied as an exact commit before its tests can be reviewed. The described control-plane migration file apps/control-plane/db/migrations/002_organization_memberships.sql was not present in the inspected remote baseline. The current control-plane bootstrap uses SQLAlchemy create_all() and the separate RLS policy file; this is not a substitute for a pre-migration upgrade test.

The milestone status remains IMPLEMENTED_UNVERIFIED based on the owner's report; no new submission/status or production migration behavior is claimed by this plan. V1 compatibility remains required. No strict BYOC execution may route through the legacy SandboxExecutor.


## PILOT-009 — Locally reported CLI and membership increment (2026-11-30)

**Evidence source:** owner-reported local execution summary. The exact source commit, diff, test logs and migration file are not yet present in the accessible remote refs. This entry records the result without representing it as independently verified by remote CI or a production-like database.

### Reported completed work

- Existing Go installation located at the user's LocalAppData Workflo toolchain path; Go reports version 1.27.4 on Windows amd64. No second toolchain was installed.
- Go source formatted; module verification, go test -count=1 ./..., go vet ./... and build reportedly passed.
- Windows binary smoke-tested with help, version and doctor --json.
- An outdated Go CLI test expectation was updated to match the newer run command behavior.
- Organization-membership migration file added locally.
- Authorization semantics corrected: non-members receive non-enumerating 404; active members without permission receive 403.
- Membership RLS setup added to the migration.
- Production database guard expectations preserved.
- Full control-plane test suite reportedly passed: 195 passed, 1 skipped, 1 warning.

### Evidence state

| Area | Reported state | Acceptance status |
|---|---|---|
| Go formatting/tests/vet/build | Passed locally | LOCAL_VERIFIED / owner-reported |
| Windows CLI help/version/doctor | Passed locally | LOCAL_VERIFIED / owner-reported |
| Control-plane suite | 195 passed, 1 skipped, 1 warning | LOCAL_VERIFIED / owner-reported |
| Migration on previous production PostgreSQL schema | Not run | NOT_VERIFIED |
| Foreign-key and production RLS behavior | Not run | NOT_VERIFIED |
| Full endpoint authorization matrix | Not run | NOT_VERIFIED |
| Concurrent idempotency | Not run | NOT_VERIFIED |
| Real OAuth and CLI-to-control-plane submission/status | Not run | NOT_VERIFIED |
| Clean-machine install | Not run | NOT_VERIFIED |
| Linux-specific validation | Not run | NOT_VERIFIED |
| Runner/Firecracker work | Not started | NOT_STARTED |

### Security decision required — legacy owner backfill

The locally reported migration maps every non-null User.org_id relationship to an owner membership. This is not accepted as a production backfill rule until the owner mapping is reviewed. User.org_id proves a legacy association in the old schema; it does not, on its own, prove the intended owner. If multiple users share an organization, assigning each one owner may silently expand privilege. A one-user heuristic is not conclusive proof either.

Required remediation:
1. Run apps/control-plane/db/audits/organization_membership_backfill_preflight.sql on a restored previous-schema database. It inventories the baseline organization/user/project relationships without writing or assigning owners. Extend it only after reviewing the exact previous production schema, including any explicit legacy creator/owner field.
2. Obtain a reviewed organization_id/user_id/role mapping with source evidence and approver for every membership to be activated; designate the owner explicitly for each organization.
3. Do not create active membership rows from User.org_id alone. Unreviewed legacy links remain in the legacy columns and audit report; those users cannot use new V2 organization APIs until an approved mapping creates their membership.
4. Organizations without an approved owner remain explicitly unowned and owner-only/destructive actions stay blocked.
5. Add ambiguous, duplicate, orphaned and conflicting-owner fixtures; they must fail closed or remain non-authorized.
6. Prove upgrade from the previous production schema under the documented migration runner and test deterministic re-application.
7. Run RLS/foreign-key tests using a PostgreSQL runtime role that is not table owner, superuser or BYPASSRLS.

The user reports that disposable PostgreSQL and staging credentials are not currently accessible. Those dependent checks remain BLOCKED_EXTERNAL; no production migration acceptance is claimed.

### Next phase

The next engineering phase is the customer runner control plane and strict execution bridge, as documented in docs/pilot/PHASE-2-RUNNER-CONTROL-PLANE-AND-KVM-PLAN.md. Entry is gated on CLI/API/migration freeze. Sequence: runner identity/enrollment -> capability and eligibility -> atomic claim/lease/fencing -> durable outbox runner adapter -> source broker -> pinned Firecracker/KVM host -> independent teardown -> signed receipt -> offline verification.

No runner, Firecracker, sandbox or agent implementation is reported as started in this increment.
