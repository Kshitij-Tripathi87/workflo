# Workflo CLI Stabilization and Environment Readiness Plan

**Purpose:** take the authenticated native CLI from implementation to a reproducible, authorized run-admission and status workflow.  
**Execution posture:** focused stabilization; one source writer, tests continuously; no sandbox/runner feature work until this plan's freeze gate passes.  
**Status:** plan only. This document does not assert that the latest locally reported submission/status implementation is present on the remote branch or verified.

---

## 1. Target outcome

A developer on a clean Windows workstation can:

1. Open the intended Workflo checkout and confirm its branch/commit.
2. Resolve the pinned Go toolchain and gofmt from the same installation.
3. Access the intended GitHub remote and the staging control plane.
4. Authenticate with Workflo using the OS credential vault.
5. Select only an organization/project to which the authenticated user currently belongs.
6. Submit a repository and immutable full commit SHA with an idempotency key.
7. Receive an honest queued/admitted result, not an execution-success claim.
8. Retrieve the same run's current status.
9. Repeat the procedure after a clean install without relying on a developer's shell history, untracked files, or manually seeded credentials.

The immediate target is one reliable SaaS control-plane path, not a runner, agent framework, microVM, dashboard expansion or full enterprise release.

## 2. Source-of-truth reconciliation

### Latest owner-reported local verification (2026-11-30)

The owner reports Go formatting, go test -count=1 ./..., go vet ./..., Go build, Windows CLI help/version/doctor smoke tests, and the full control-plane suite (195 passed, 1 skipped, 1 warning). Treat these as LOCAL_VERIFIED / OWNER_REPORTED until the exact source commit, test logs and CI artifacts are available in the review branch. They do not prove PostgreSQL migration upgrade behavior, production RLS, the full endpoint authorization matrix, idempotency concurrency, real OAuth, staging persistence or clean-machine installation.

The reported local Go toolchain is Go 1.27.4. The module's go 1.25.5 directive is a minimum toolchain requirement. CI remains pinned to Go 1.25.5 to test the declared minimum; the Windows preflight must accept any installed Go version greater than or equal to that minimum and ensure gofmt comes from the selected GOROOT/bin.

## 2. Source-of-truth reconciliation

The following must be reconciled before testing or merging:

| Item | Remote baseline observed | Required action |
|---|---|---|
| Go OAuth | PR #78 branch has device login/status/logout and OS-vault storage | Keep as the authentication foundation; validate its dependency/PR status |
| Go run | Current remote branch contains run --dry-run syntax preview only | Bring the exact submission/status implementation commit into the review branch |
| Go status | No native status command is evidenced in the remote Go branch inspected | Verify actual command, API client, response model and error handling |
| Membership migration | apps/control-plane/db/migrations/002_organization_memberships.sql is absent from the inspected remote baseline | Make the migration a tracked source artifact before calling it testable |
| Control-plane migration system | Existing bootstrap uses SQLAlchemy create_all() plus db/rls/001_tenant_rls.sql; no control-plane ordered migration runner was found in the inspected tree | Define and document how 002 is ordered, recorded, locked and applied exactly once |
| V2 run contract | The versioned submission/status behavior in the local report is not visible in the inspected remote baseline | Confirm routes, schemas, scopes and DB constraints from the pushed commit; do not infer or silently invent a contract |
| Strict execution | Existing V1 dispatcher calls the legacy SandboxExecutor | V2 admission must not accidentally reach that dispatcher as a strict BYOC execution path |

**Rule:** a status from a local report is IMPLEMENTED_UNVERIFIED until its exact commit, changed files and test evidence are available in the review branch. A local uncommitted checkout must not be reset, cleaned or overwritten to achieve synchronization.

## 3. Gate 0 — workstation, PATH and access readiness

Run the Windows preflight from the repository root:

```powershell
Set-ExecutionPolicy -Scope Process Bypass -Force
.\scripts\dev\workflo-preflight.ps1 -RepairCurrentSessionPath -CheckGitHubAccess -RequirePython -CheckGoDependencies

# Optional local integration prerequisites, after the test venv and local services are ready:
.\scripts\dev\workflo-preflight.ps1 -RepairCurrentSessionPath -CheckGitHubAccess -RequirePython -CheckGoDependencies -CheckDocker -CheckPostgres
```

The script:
- checks the Git checkout, active branch (including detached CI checkouts), commit and dirty working tree;
- confirms apps/workflo-cli-go/go.mod and reads its required Go version;
- finds an existing Go install in PATH or common Windows install locations;
- checks that go.exe and gofmt.exe come from the same selected Go installation;
- checks Go GOROOT, GOPATH, GOBIN, target OS/architecture and module proxy configuration without printing proxy credentials;
- optionally adds the existing GOROOT\bin and Go executable install directory to the current process PATH;
- checks Python 3.11+ and python -m pip when requested;
- verifies configured Git remote access without printing the remote URL;
- optionally downloads and verifies Go modules with -CheckGoDependencies;
- optionally checks Docker Engine and Compose with -CheckDocker;
- optionally connects to WORKFLO_TEST_POSTGRES_URL with SQLAlchemy and rejects a superuser, BYPASSRLS or table-owning role with -CheckPostgres;
- optionally checks gh auth status and an unauthenticated HTTPS control-plane health endpoint.

The PostgreSQL probe requires SQLAlchemy and asyncpg in the active Python environment. It must use a disposable test database, never a production DSN. It verifies connectivity and basic role posture; it does not prove migration correctness, RLS policy enforcement, or tenant isolation.

It does not install tools, alter permanent user/system PATH, change Git credentials, print secrets, create credentials, or mutate repository files.

### Required local tools

| Tool | Required for this slice | Expected |
|---|---|---|
| Git for Windows | Yes | Available on PATH; remote read access confirmed |
| Go | Yes | At least the version declared by go.mod (currently 1.25.5); newer compatible versions are accepted |
| gofmt | Yes | From the same Go GOROOT\bin as go.exe |
| Python | Yes for API/migration tests | Python 3.11+, python -m pip works |
| GitHub CLI (gh) | Optional | Required only for workflows using gh; Git remote auth is independent |
| PostgreSQL client/service | Required for migration validation | Isolated PostgreSQL test database and non-owner runtime role |
| Docker | Optional local aid | May run the test PostgreSQL service; never proof of production sandbox isolation |
| Node/pnpm | Not required | Defer because dashboard/frontend is not part of this milestone |
| Firecracker/KVM | Not required yet | Separate runner gate, after CLI freeze |

### Verify the Go PATH explicitly

```powershell
where.exe go
where.exe gofmt
Get-Command go -All
Get-Command gofmt -All
go version
go env GOROOT GOPATH GOBIN GOOS GOARCH GOTOOLCHAIN
```

Expected: Go reports the version pinned in apps/workflo-cli-go/go.mod; gofmt resolves under that same GOROOT\bin. If the existing installation is found but absent from PATH, use the preflight's current-session repair. Do not install a second Go distribution to work around a PATH issue.

For the CLI binary itself, choose a known GOBIN and add it to the session before smoke testing:

```powershell
$env:GOBIN = Join-Path $env:LOCALAPPDATA 'Programs\Workflo\bin'
New-Item -ItemType Directory -Force -Path $env:GOBIN | Out-Null
$env:Path = "$env:GOBIN;$env:Path"
```

Permanent PATH changes are an operator choice; they are not made by the preflight script.

### Access checks

| Access boundary | Evidence |
|---|---|
| Local repository | Root, active branch, commit SHA and dirty-file count |
| GitHub remote | git ls-remote origin HEAD succeeds |
| GitHub PR review | Authenticated gh auth status where gh is used |
| Go dependencies | go mod download and go mod verify succeed from the module |
| Python test environment | Python 3.11+ and pip resolve; app test dependencies import in the project venv |
| Staging control plane | Explicit origin's /v1/health answers over HTTPS; this is only a health check |
| OAuth / OS vault | Real device login, auth status, token refresh and logout succeed on the target OS |
| PostgreSQL | Test DSN connects as the intended non-owner runtime role; never print the DSN |
| Private repository access | Customer/GitHub installation can fetch the chosen repository and SHA from the authorized runner context |

A health response is not authentication. GitHub repository read access is not proof of GitHub App installation permission. A configured DB variable is not proof of DB connectivity or RLS behavior.

## 4. Gate 1 — validate the Go client

Run from apps/workflo-cli-go after Gate 0:

```powershell
gofmt -w cmd internal
go mod tidy
go mod verify
go test -count=1 ./...
go vet ./...
go build -o "$env:TEMP\workflo.exe" ./cmd/workflo
```

On Linux CI, also run go test -race -count=1 ./.... Keep race detector separate from Windows validation if the selected Windows runner does not have a supported CGO toolchain.

Then test clean installation from a disposable output directory:

```powershell
$env:GOBIN = Join-Path $env:TEMP 'workflo-clean-bin'
New-Item -ItemType Directory -Force -Path $env:GOBIN | Out-Null
go install ./cmd/workflo
$env:Path = "$env:GOBIN;$env:Path"
where.exe workflo
workflo --help
workflo --version
workflo doctor --json
```

The current remote main branch exposes help/version/doctor and offline run preview. Do not execute auth, submit or status smoke tests against a checkout that does not include the OAuth and run implementation commits. Once those exact commits are present in the tested branch, add login/status/logout, submission/status JSON, exit-code and no-credential-leak cases to the clean-install check.

### Required CLI test cases

- missing, duplicate, unknown and conflicting flags;
- malformed repo URL, wrong host, abbreviated SHA, uppercase SHA, all-zero SHA and invalid commit;
- no implicit local execution when API submission is requested;
- missing token, expired token, revoked token and refresh-token rotation;
- OS vault unavailable, write failure and logout behavior;
- API timeout, TLS failure, redirect, oversized response and malformed JSON;
- 401, 403, 404, 409, 429, 5xx and transport errors map to honest CLI errors;
- JSON output is stable and machine-readable; non-JSON output does not expose secrets;
- queued/admitted is never printed as executed/completed.

## 5. Gate 2 — validate the membership migration

The migration must be validated against a database created from the previous production schema, not a fresh create_all() database.

### Migration sequence

1. Build an isolated PostgreSQL database from the prior schema snapshot and seed representative legacy organizations, users, projects, OAuth rows and existing tenant data.
2. Record row counts and owner/membership facts before migration.
3. Apply migration 002 using the repository's actual migration command and schema-owner connection.
4. Verify membership table, constraints, indexes, foreign keys, role/state checks and migration ledger/ordering.
5. Verify deterministic mapping only where the owner mapping is explicitly known and approved.
6. Force a fixture with an ambiguous or missing owner mapping; the migration must fail or leave that organization explicitly unowned, never select an arbitrary user.
7. Confirm legacy User.org_id and User.project_id remain intact for compatibility.
8. Start the control plane with a non-owner, non-superuser, non-BYPASSRLS runtime role.
9. Execute membership visibility, project discovery and connection-pool context-isolation tests.
10. Re-run migration according to the documented idempotency policy; it must not duplicate membership records or silently rewrite roles.

### Migration acceptance

**Do not approve the reported blanket mapping of every non-null User.org_id row to an owner membership without an owner-reviewed mapping artifact.** A legacy organization association does not, by itself, identify the intended owner. If multiple users point at one organization, assigning all of them owner silently creates multiple privileged owners. Choosing one by insertion order, oldest user, email sort, lowest ID or a one-user-only heuristic is also arbitrary.

Before changing the migration, generate a read-only backfill report grouped by organization. The repository now includes apps/control-plane/db/audits/organization_membership_backfill_preflight.sql for the baseline columns organizations(id,name), users(id,org_id,project_id) and projects(id,org_id). It runs in a repeatable-read, read-only transaction and rolls back. It reports linked-user IDs/counts, project counts, missing/cross-organization default-project links, users without organizations and organizations with zero/one/multiple linked users. It deliberately leaves approved_owner_user_id NULL and never chooses an owner.

Run this report only against a restored copy of the immediately previous schema first. If the actual production schema has additional creator/owner fields or different columns, inspect that exact schema and extend the audit rather than assuming these baseline fields are present.

The report must include:
- organization ID and name;
- count and identifiers of linked users;
- whether a legacy creator/owner field exists and whether it is populated;
- whether projects exist and which legacy user/project links point to them;
- orphaned user organization references and organizations with no linked users;
- proposed role and evidence source for each row.

Use an explicit, reviewed mapping file/table for owner assignments. Apply these deterministic rules:
1. An organization may receive an owner membership only when a human-reviewed mapping names that exact organization_id and user_id, and the user is proven to belong to that organization.
2. Do not infer an owner or any active role from User.org_id alone, row order, creation timestamps, email address, the first linked user or a one-user-only heuristic.
3. Do not create an active OrganizationMembership row from a legacy association alone. Preserve unreviewed links in the legacy columns and the read-only audit report. Create active membership rows only from an explicit, human-reviewed organization_id/user_id/role mapping. This is the cut-over rule: unreviewed legacy users cannot use the new V2 organization APIs until their memberships are approved and created.
4. If an organization has no reviewed owner mapping, leave it explicitly without an active owner and block owner-only/destructive organization operations until reviewed.
5. Duplicate organization/user rows, broken foreign keys and conflicting owner mappings must fail with a clear diagnostic, not be silently skipped or resolved by ordering.
6. Keep a machine-readable report of applied membership mappings, approver/source evidence and pending legacy associations in the migration evidence packet. Do not store secrets or unnecessary personal data.

- No arbitrary owner role backfill.
- No destructive drop of legacy columns in the same migration.
- No broad policy such as USING (true) for reads or writes.
- Membership bootstrap and membership administration are distinct, constrained operations.
- App-level authorization resolves a current active membership before binding org/project RLS context.
- Database integration tests run on real PostgreSQL with the runtime role—not SQLite.
- A database created from the immediately previous production schema upgrades without loss or silent privilege elevation.
- An ambiguous legacy fixture fails closed or remains non-authorized pending explicit review.
- A second migration application follows a documented no-op/reject policy and never creates duplicate memberships.
- Rollback/recovery behavior is documented and tested on disposable data.

If the control-plane migration folder/runner is absent, add the smallest ordered migration mechanism required for this migration. A SQL file alone is not a production migration.

## 6. Gate 3 — API authorization, admission and idempotency

Keep V1 API-key behavior compatible. V2 user-run routes must be additive and must use the OAuth user principal—not an API key or runner credential.

### Submission checks

- Bearer token signature, expiry, revocation and required workflo:runs:create scope.
- Active membership is resolved from the database on each request; JWT organization_id or workspace_id snapshots are not authorization proof.
- Project must belong to the selected organization.
- Server-side permission must include run.create; viewer is denied.
- Repository identity is normalized and immutable commit SHA is exactly 40 lowercase hex characters.
- Idempotency-Key is required, bounded and persisted with a canonical request digest.
- Same key + same canonical payload returns the original run.
- Same key + different payload returns 409 Conflict.
- Concurrent duplicate submissions create exactly one run, attempt and outbox intent.
- Run, first attempt, idempotency key and outbox intent are committed atomically.
- V2 admission cannot fall through to legacy SandboxExecutor; with no runner bridge, state stays queued or is explicitly rejected as runner unavailable according to the frozen contract.
- Audit event records principal, org, project, run and request ID without credentials or source contents.

### Status checks

- Requires valid user token and workflo:runs:read scope.
- Requires current active membership and access to the run's project.
- Authorized run returns the actual persisted status and timestamps.
- Cross-organization or cross-project run ID is non-enumerating (404).
- Unknown run ID is also 404.
- Status does not imply that a runner claimed the job, a VM booted, or tests ran.
- If execution has not started, report queued/admitted; do not manufacture logs, results or receipts.

### Required API matrix

| Scenario | Expected |
|---|---|
| Valid authorized submission | 202/frozen queued response; one durable run, attempt and outbox row |
| Invalid or abbreviated SHA | 400 or schema-defined 422; no row persisted |
| Missing/invalid bearer token | 401; no row persisted |
| Missing required scope | 403; no row persisted |
| Non-member organization | Non-enumerating 404 |
| Viewer submits run | 403; no row persisted |
| Project belongs to another organization | 404 or frozen authorization denial; no row persisted |
| Same key and same payload | Original run returned; no duplicate rows |
| Same key and changed payload | 409; original run unchanged |
| Concurrent same-key/same-payload requests | Exactly one logical admission |
| Authorized status retrieval | Persisted status returned |
| Cross-organization status retrieval | 404; no run metadata disclosed |
| V1 API-key submission | Existing contract remains unchanged |

Do not move to the next gate until API tests include both allowed and denied calls plus database assertions proving that denied calls did not persist run state.

## 7. Gate 4 — real CLI-to-control-plane acceptance

Use a staging environment backed by an isolated PostgreSQL database and the same auth/RLS posture intended for the pilot.

```powershell
workflo auth login
workflo auth status
workflo doctor --json
workflo doctor --control-plane https://<staging-origin> --json

# Use the exact flags and project-selection mechanism frozen by the V2 CLI contract:
workflo run --repo https://github.com/<owner>/<repository> --ref <full-commit-sha>

workflo run status <run-id>
```

Capture and compare:

1. CLI request method/path, sanitized request ID and idempotency key fingerprint (not secret values).
2. API response status and response schema.
3. DB run, attempt and outbox rows.
4. Organization/project membership and role used for authorization.
5. CLI output and exit code for each allowed/denied case.
6. Second request with the same idempotency key.
7. Status response after submission.
8. Confirmation that V2 admission did not invoke the legacy executor.

Use synthetic repositories/fixtures and test credentials. No production tokens, customer source contents or long-lived GitHub credentials in test logs.

## 8. Gate 5 — freeze checklist

The CLI milestone is VERIFIED only when every item below is evidenced:

- [ ] Exact implementation branch/commit is pushed and reviewable.
- [ ] No unreviewed or ambiguous local changes were overwritten.
- [ ] Windows preflight passes; Go and gofmt resolve from the same pinned install.
- [ ] Linux CI formatting, race tests, vet and build pass.
- [ ] Windows CI test, vet, build, install and smoke pass.
- [ ] Supported cross-compilation targets pass.
- [ ] Clean installation and first-run commands pass.
- [ ] OAuth login, refresh, logout and target-OS credential storage pass.
- [ ] PostgreSQL pre-migration upgrade test passes.
- [ ] Ambiguous ownership case fails safely.
- [ ] RLS membership and project isolation pass under a non-owner runtime role.
- [ ] All API positive/negative cases pass.
- [ ] Idempotency replay and concurrency tests pass.
- [ ] CLI submission/status end-to-end test passes against staging.
- [ ] V1 compatibility tests pass.
- [ ] No denied request creates persisted run/attempt/outbox rows.
- [ ] Queued/admitted is never represented as sandbox execution.
- [ ] Test evidence records commands, exit codes, environment class and commit SHA.

If any test is not run due to unavailable local access, mark it BLOCKED or NOT RUN; do not mark it passed because CI compiled a different commit.

## 9. Focused execution order

1. Reconcile source: obtain the exact local implementation commit; compare changed files against the review branch; preserve all local changes.
2. Clear environment blockers: run the preflight, fix PATH/access, pin the existing Go toolchain and prepare the isolated Python/PostgreSQL test environment.
3. Validate Go: format, dependency integrity, tests, vet, build, clean install and Windows/Linux smoke tests.
4. Validate migration: apply 002 to a pre-migration PostgreSQL snapshot; test data mapping, ambiguity, RLS and re-run behavior.
5. Validate API: auth, membership, project scope, SHA, idempotency concurrency, no-dispatch and status isolation.
6. Validate end to end: login → doctor → run → status; compare CLI/API/database evidence.
7. Freeze: publish test evidence, mark the CLI slice verified or list exact blockers, and only then open the runner/Firecracker milestone.

Parallelize independent test execution and CI, not concurrent source edits to the same files. Keep each fix small, re-run the narrow failing suite, then the complete gate. Do not expand into agents, dashboard, billing or sandbox features during this stabilization increment.

## 10. Immediate post-freeze milestone

Only after the CLI gate passes, start the deterministic BYOC execution vertical slice:

**durable run admission → authenticated customer runner → fenced claim/lease → pinned source fetch → fresh Firecracker/KVM microVM → host-side teardown → signed receipt → independent offline verification.**

The V2 run admission must remain queued until that runner bridge exists. Docker, bwrap and namespace-only execution may be development tools but can never satisfy the strict production gate.
