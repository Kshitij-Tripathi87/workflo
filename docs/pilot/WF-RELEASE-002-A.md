# WF-RELEASE-002-A · Workspace identity and tenant foundation

12 December 2026 · [Draft #126](https://github.com/Kshitij-Tripathi87/workflo/pull/126). Base `7fab4af59ede328a20a60960d9d367694ac196af`. Tested implementation `127358759ebd53cb1ff1cfc820db24dd80034755`. Scope covers the FastAPI control plane, owner SQL migrations, dashboard state model and CI. The native pilot in #125 stays separate. Independent security and owner review remain open.

## Contracts and authorization

An account keeps its original personal organization and project for login and legacy CLI compatibility. Signup creates an owner membership. During upgrade only a single unambiguous user in an existing organization receives ownership. Reconcile other organizations under controlled operator review before enabling access. A membership is the unique (organization ID, user ID, role) assignment with one role per pair. Project membership is a grant on an existing organization membership. Composite references prohibit crossing organizations. Removing membership cascades project grants. Teams are outside this initial direct-grant model.

The live FastAPI OpenAPI schema defines the following paths below `/v1/workspaces`. Memberships contain org_id, user_id and role. Projects contain id, org_id and name. The organization UUID is a selector. Only the server assigns authority.

| Method and path | Rule |
|---|---|
| GET root, GET /invitations | Only the current user's memberships and unexpired invitations |
| POST /invitations/{invite_id}/accept | Bound existing account, single use, issuer rechecked |
| GET /{org}/members, GET /{org}/audit | Owner or admin |
| POST /{org}/invitations, DELETE /{org}/invitations/{id} | Owner or admin. Only owner grants admin. No owner invitations |
| DELETE /{org}/members/{member} | Owner or admin. Owner protected. Only owner removes admin |
| GET /{org}/projects | Admin and owner see all. Other roles need explicit grants |
| POST /{org}/projects, PUT or DELETE /{org}/projects/{project}/members/{member} | Owner or admin |
| Legacy /v1/orgs/{org_id} deletion and export | Personal organization owner under PostgreSQL |

Invitations target existing user UUIDs and expire after 48 hours. Delivery is in-app. No email or ownership-transfer workflow. To change a role, revoke, invite again and grant projects again. Each workspace mutation writes actor, action, target and timestamp within its transaction. Revocation blocks subsequent organization access even with a previously issued session. It leaves memberships in other organizations intact.

| Role | Organization controls | Members, grants, projects and audit | Project visibility | Reserved downstream authority |
|---|---|---|---|---|
| Owner | Yes | Yes | All | None implicit |
| Admin | No | Yes, with limits above | All | None implicit |
| Lead | No | No | Assigned | Policies and reviews |
| Developer | No | No | Assigned | Submit runs |
| Reviewer | No | No | Assigned | Review |

The 40-case permission test covers eight action labels across five roles. Downstream permissions are definitions only. No scheduler, runner or evidence endpoints gain access through these labels. The TypeScript model in apps/dashboard/lib/workspace.ts clears projects on switching or logout and rejects late or mismatched responses. Full shared UI integration remains phase D.

## Sessions and operations

Preserve /oauth/* and /v1/auth/* on one token service. Use password login for the workflo:workspace scope. A device token cannot request this scope. Project API keys retain their separate path. Reauthentication is required for new workspace privileges. Both refresh handlers use the same family lock and consumed marker. A replay revokes descendants. Device exchanges lock the code. Only unexpired legacy access verifiers for the verified subject retain a temporary compatibility path.

For a new deployment provision separate strong JWT_SECRET, MASTER_KEK_HEX and TOKEN_LOOKUP_KEYS. The last is a comma-separated list of one to three version:64-hex-digit entries, active version first. Use independent random 32-byte keys, keep values outside source control and retain previous versions through the latest access or refresh expiry plus five minutes. Never replace material under the same version. Production startup rejects missing referenced versions. Existing encrypted fields still need their original KEK. Enable RLS_ENABLED. SQLite cannot serve shared workspaces.

1. Drain both prefixes and stop old writers. Back up the database and secure matching keys separately.
2. From apps/control-plane run `DATABASE_URL="$OWNER_DSN" python -m app.db.bootstrap_schema`. Use a separate schema owner. The ordered SQL ledger checks SHA-256 and serializes migrations. Review token_cutover counts and access_until, then retire the legacy bridge after expiry. The legacy refresh cutover leaves pair-wide access revocation unchanged.
3. Use a non-owner NOSUPERUSER NOBYPASSRLS runtime without schema creation or owner inheritance. Grant only required table operations. Keep ledger and cutover writes owner-only. The CI grants are for disposable tests. Production checks 24 required policies across 13 tables.
4. Verify cross-tenant denials, single-use exchange and audit before resuming service. Recover forward. Do not restart old writers or reactivate cutover refresh credentials.

Tenant context is transaction-local. The trusted control plane sets identity from verified credentials and selects the organization only after a membership check. Direct SQL tests use the restricted application role with the normal request context. This model assumes customers cannot use that database login or set their own PostgreSQL session variables. It does not isolate against a compromised application runtime. Authentication infrastructure and internal worker tables are separate trust boundaries. Security approval, a production key-recovery exercise and a live desktop integration test remain outstanding.

## Verification ledger

All rows use `127358759ebd53cb1ff1cfc820db24dd80034755`. P/F/S denotes passed, failed, skipped. Repeated runs are the same suite. Local Linux x86_64, Python 3.12.16, pytest 9.2.0, PostgreSQL 16.2, Node 24.24.0. Local control-plane commands ran in apps/control-plane with local package src directories in PYTHONPATH. WORKFLO_TEST_OWNER_DSN and WORKFLO_TEST_POSTGRES_URL point to separate disposable schema-owner and runtime logins. Synthetic inputs only.

| Environment and command | Exit | P/F/S |
|---|---:|---|
| Local fresh and repeat `DATABASE_URL=$OWNER_DSN python -m app.db.bootstrap_schema` | 0 each | 2/0/0 |
| Local `python -m pytest -q -rs --tb=short --junitxml=/tmp/002all.xml` | 0 | 236/0/0 |
| Local `python -m pytest -W error::pytest.PytestUnhandledThreadExceptionWarning -q -rs --tb=short --junitxml=/tmp/002strict.xml` | 0 | 236/0/0 |
| [PR CI](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/48951444491) Ubuntu, Python 3.11, PostgreSQL 16, `python -m pytest -q -rs --junitxml=/tmp/control.xml` | 0 | 236/0/0 |
| [Push CI](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/48951440678) same environment and command | 0 | 236/0/0 |
| Local `ruff check app/api/v1/workspaces.py app/services/oauth_token_service.py app/db/migration_runner.py tests/test_workspace*.py tests/test_postgres_oauth_token_lifecycle.py` | 0 | 1/0/0 |
| Local TypeScript check from repository root `../workflo/apps/dashboard/node_modules/.bin/tsc --strict --skipLibCheck --target es2020 --module commonjs --outDir /tmp/002ui apps/dashboard/lib/workspace.ts` | 0 | 1/0/0 |
| Local Node state assertions below | 0 | 4/0/0 |

```sh
node -e 'const {switchWorkspace:s,receiveProjects:r,initialWorkspace:i}=require("/tmp/002ui/workspace.js"),a=require("node:assert/strict"),x=s(i,{org_id:"A"}),y=s(x,{org_id:"B"});a.equal(r(y,x.revision,[{org_id:"A"}]),y);a.equal(r(y,y.revision,[{org_id:"A"}]).membership,null);a.equal(r(x,x.revision,[{org_id:"A"}]).projects.length,1);a.equal(s(x,null).projects.length,0)'
```

Nine tests use live PostgreSQL, including eight runtime cases and one owner migration rehearsal. The rest include unit and SQLite regression coverage. The first local run emitted an aiosqlite thread exception during audit test cleanup. The strict rerun did not reproduce it and emitted four other collection/deprecation warnings. Each CI job emitted three warnings.

The owner rehearsal uses a synthetic legacy schema with bare and envelope-shaped verifier values, verifies refresh-only cutover, idempotence, drift rejection and failed-DDL rollback. It does not prove live customer upgrades. The runtime checks include two accounts with independent organizations, all five roles, grant removal, cross-organization reads and writes, foreign key enforcement, expired context after commit, device and refresh races, replay revocation, key overlap and logout.

Disposable local backup rehearsal under the isolated cluster administrator, separate from runtime tests. Commands below exited 0 (one restore scenario, 1/0/0). The source and restored snapshots matched on migration versions and checksums, 33 workspace audit rows, 11 memberships, 15 projects, 15 token rows and 24 policies. Without context, the restored runtime login observed zero projects and zero memberships. This verifies selected counts, not full data equivalence.

```sh
pg_dump -d wf002 -Fc -f /tmp/wf002.dump
createdb -O wf_owner wf002_restore
pg_restore -e -d wf002_restore /tmp/wf002.dump
for db in wf002 wf002_restore; do
psql -d "$db" -At -c "SELECT version,checksum FROM workflo_migrations ORDER BY version; SELECT count(*) FROM workspace_audit; SELECT count(*) FROM organization_memberships; SELECT count(*) FROM projects; SELECT count(*) FROM oauth_tokens; SELECT count(*) FROM pg_policies WHERE schemaname='public'" > "/tmp/$db.inspect"
done
cmp /tmp/wf002.inspect /tmp/wf002_restore.inspect
psql -U workflo_runtime -d wf002_restore -At -c "SELECT count(*) FROM projects; SELECT count(*) FROM organization_memberships"
```

The #125 packaging retry [48949663122](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/48949663122) succeeded without changing its worktree. A successful retry does not establish a permanent fix for intermittent macOS resource contention.
