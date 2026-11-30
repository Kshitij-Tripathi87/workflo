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
