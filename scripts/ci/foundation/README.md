# Reproducible foundation commands

Scope: Linux amd64, **CPython 3.11.18**, pnpm 9.12.0 and Go 1.25.5. This is a
fourteen-project CI test kit, not every repository product or a production
deployment environment. Run locally from an isolated branch worktree; scripts
refuse an ordinary local checkout. No automatic system, browser, Firecracker,
jailer or KVM installation occurs. The preserved original checkout stays intact.

Use the approved interpreter and tools explicitly when they are not on PATH:

```sh
make bootstrap PYTHON=/path/to/python3.11 PNPM=/path/to/pnpm
make baseline PYTHON=/path/to/python3.11 GO=/path/to/go PNPM=/path/to/pnpm
make check PYTHON=/path/to/python3.11 GO=/path/to/go PNPM=/path/to/pnpm
make test-ts PYTHON=/path/to/python3.11 PNPM=/path/to/pnpm
make python-test PYTHON=/path/to/python3.11
make test-go PYTHON=/path/to/python3.11 GO=/path/to/go
make test-rls PYTHON=/path/to/python3.11
```

`FOUNDATION_ENV` defaults to a task-named environment under the sibling
`.toolchains` directory. Set it explicitly for another authorized temporary path.
Existing environments need this task's ownership marker; an arbitrary environment
will not be overwritten. `REPORT_DIR` optionally selects a fresh evidence folder;
otherwise each check gets a new `/tmp/workflo-foundation-*` directory. A previous
summary is never silently replaced. Cross-built binaries stay in a separate
temporary directory; their paths, sizes and hashes are retained in the summary.

Bootstrap installs **hash-verified public wheels**, then the fourteen local
projects with `--no-deps --no-build-isolation`, and runs dependency consistency
checks. Build tools are locked too. It runs no customer-source hooks or npm
workspace lifecycle hooks, downloads no browsers and executes no sandbox. Local project packaging is the
repository's existing setuptools build step. pnpm uses `--frozen-lockfile` and
the existing package-manager pin and `--ignore-scripts`, avoiding the legacy npm
shim's unfrozen Python-engine postinstall. Actual TS/CI09 regressions still run;
this does not skip a test/security gate. Bootstrap no longer creates a secrets directory.

The local Python project roots include the twelve used by Architecture Review,
plus the worker host and guest engine for baseline unit suites. Only runtime,
dev and control-plane postgres requirements are included; no training, model,
service or privileged Linux extras. This scope does not freeze adjacent product
environments, final guest images or release artifacts.

## PostgreSQL is required for a successful full check

`check`/`baseline` run TS root checks and CI09 process regressions, schema export/
tests, Python CLI, worker host/engine, gateway, control-plane and Go checks.
Commands continue across independent test failures to retain evidence, then the
overall process fails if any command fails. The shell wrappers and Make targets
propagate that failure; they never print a placeholder success.
`baseline` re-executes Turbo tasks with the installed version's documented
TURBO_FORCE behavior. `check` may use valid task caches; pass FRESH=1 for a fresh
check or test-ts run. Cache hits are retained as cache evidence, not counted as
new test execution. The CI09 actual-process regression always runs directly.

Python checks force CI mode. Missing PostgreSQL configuration fails the existing
integration test; it does not become a skip. For local execution use a freshly
provisioned loopback database **workflo_rls_ci** and runtime role
**workflo_runtime**, following the test-only SQL fixture and owner bootstrap in
`.github/workflows/control-plane.yml`. Only that isolated loopback fixture is
accepted by the foundation script. Do not point these tests at a shared/production
database. No database is automatically installed or provisioned by `make check`.

Set WORKFLO_TEST_POSTGRES_URL through the environment after provisioning. The
known **BL-02** post-commit API-key refresh must remain red until P5.7 is separately
authorized after C2 and specific written C3 approval. A red PostgreSQL job is not
permission to change production RLS/auth code or suppress its failure. Existing
worker unit skips and development results do not establish real-KVM enforcement.
The summary explicitly leaves real-KVM acceptance BLOCKED/NOT RUN.

## Updating the lock

`lock.py check` verifies source declaration identities and the accepted P3.5
observed versions used as pins. Explicit regeneration, using the existing approved
uv resolver, is a reviewed dependency-input change:

```sh
/path/to/python3.11 scripts/ci/foundation/lock.py generate --uv /path/to/uv
/path/to/python3.11 scripts/ci/foundation/lock.py check
```

The resolver uses public PyPI, binary distributions, an explicit existing Python
interpreter and no automatic interpreter downloads. `requirements-ci.in` records
fourteen project hashes, their external requirements and retained P3.5 pins.
`requirements-ci.txt` pins all resolved versions/hashes. Newly frozen additional
gate dependencies are new observations, not reconstructed historical evidence.
Freeze is not vulnerability remediation: the new dependency gate must still
report known advisories. A malicious/incorrect hash must fail installation.

## Go artifact identity

```sh
/path/to/python3.11 scripts/ci/foundation/toolchain.py \
  --archive /approved/cache/go1.25.5.linux-amd64.tar.gz \
  --go-root /approved/go
```

This verifies the official archive SHA256, every installed distribution file and
the exact file inventory, then the executable version with GOTOOLCHAIN=local.
It does not download/install a different compiler or upgrade the Go module.
The official identity comes from the [Go download index](https://go.dev/dl/?mode=json&include=all).
Fresh archive/file verification cannot retrospectively authenticate PILOT-003/004's
third-party go-bin wheel. Production/release provenance and independent acceptance
remain separate; a checksum or passing cross-build is not security assurance.
