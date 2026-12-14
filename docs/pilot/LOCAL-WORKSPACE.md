# Start the shared Workflo workspace

This runs the built dashboard and control plane locally with synthetic data. Use a private Linux x86_64 development machine, an unprivileged user, Python 3.12 with venv, Node 24, npm, OpenSSL 3 and Chromium system libraries. Work from the repository root on the revision being tested. Keep both app directories free of .env files.

## First use

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r scripts/requirements-local.txt
.venv/bin/python -m playwright install chromium
(cd apps/dashboard && npm ci && NEXT_TELEMETRY_DISABLED=1 npm run build)
```

For an already installed compatible Chromium, set `CHROMIUM` to the absolute executable path instead of installing the Playwright browser. The Python wheels include local PostgreSQL and Redis binaries. Never distribute them as production dependencies. Next may regenerate next-env.d.ts and tsconfig.json during the build. Review any diff before committing. Rebuild when dashboard source changes.

## Start

```bash
.venv/bin/python scripts/local_workflo.py
```

1. Wait for the HTTPS readiness line and the private account file path. Open https://127.0.0.1:3247 in a local browser. The certificate is self-signed, generated for this launch and valid for one day. Check the browser fingerprint against `openssl x509 -in "$HOME/.local/state/workflo-five-day/local.crt" -noout -fingerprint -sha256` before accepting a local exception. Never disable TLS validation globally.
2. Open `~/.local/state/workflo-five-day/owner.json` privately. Enter its email and password in **Work email** and **Password**, then select **Sign in**. Keep the file out of screenshots, Git and chat.
3. Select **Projects**. Compare the visible project UUID with project_id in the file. Signup creates this owner, organization and project through the real API. The page also exposes policy configuration. Leave the immutable policy unpinned until a repository, image and runner pool have been selected.
4. Sign out. Stop the launcher with Ctrl+C. Restart with the same command to reuse the project. Wait for shutdown before running a second instance.

## Repeatable browser check

With the launcher stopped, run

```bash
.venv/bin/python -u scripts/local_workflo.py --smoke
```

This starts the same services, pins the generated public key for one Chromium process, signs in, matches the API membership and rendered project to the saved UUIDs, signs out, verifies that the revoked cookie is refused and stops the services. Run twice to check persistence. The real five-attempt rolling IP limit applies. If throttled, wait 300 seconds from the latest attempt. Never clear Redis to bypass it.

## What runs

| Loopback port | Service | Readiness |
|---|---|---|
| 55472 | Private PostgreSQL cluster with control and sessions databases | Schema owner applies checksummed migrations and RLS. Runtime and dashboard use separate restricted roles. |
| 56372 | Password-protected Redis with append-only storage | PING, process identity and C7 shared quota probe |
| 8247 | Uvicorn over HTTPS | Production configuration guards, normal lifespan, disabled proxy header rewriting and /v1/health |
| 3247 | Next via ingress.mjs | Session preflight and real HTTPS response |

The same-origin /api/workspace route exchanges credentials with /v1/auth/login. An opaque cookie references an encrypted PostgreSQL session. Membership and project calls use /v1/workspaces and /v1/workspaces/{org}/projects. No tokens are pasted into the browser. No customer code runs in this exercise.

The existing root Compose file only describes db, redis and minio. Optional validation with `docker compose config -q` does not start the application. This launcher never contacts Docker, provisions MinIO, or modifies existing volumes.

## Recovery

All generated development state lives in the private directory `~/.local/state/workflo-five-day`. Use a trusted account on a single-user machine. PostgreSQL and Redis use password authentication on loopback, without network TLS. Keep the state directory private, including its logs, generated passwords, encryption keys and local signing material. These are development credentials only.

- An occupied port or lock means stop the other instance or resolve the port conflict first. Do not terminate unrelated processes.
- If initialization fails, check disk space, permissions, executable availability and the private postgres.log. Fix the dependency and retry. Do not delete volumes, rotate keys or run migrations with the API role.
- If persistent keys or the cluster are missing, recover a matching private state backup. For an independent rehearsal, use a fresh private HOME and an absolute CHROMIUM path. Preserve the original directory.
- If the dashboard build is missing or stale, rebuild before startup. Never replace the ingress launcher with plain next start.

This local flow does not qualify external routing, production recovery, guest execution, teardown or receipt trust.

## Exercise a project and inspect admission

Keep the launcher running. In a second terminal on the same machine, from the repository root, run

```bash
.venv/bin/python -u scripts/local_journey.py
```

Use the same HOME as the launcher. If you use an installed Chromium, set CHROMIUM in the second terminal too. This is a development exercise for a disposable local profile. Each invocation creates two synthetic accounts, a project, a permanent test policy with a synthetic image digest and pool UUID, and one queued run. It uses two of the five allowed logins per 300 seconds. It never enrolls a runner. Do not point it at a customer environment.

The Owner invites the existing Developer by UUID and grants project access. Under **Projects**, review the pinned repository, image and pool. The Developer selects the project, opens **Runs** and submits the checkout's full Git SHA. The script checks replay, conflict, role restrictions, export, mobile width and denial after grant removal. Its last line identifies a private folder containing admission.json and inspection.json. The exercise leaves the test accounts separate from the launcher's original owner.

For a manual inspection, open **Runs**, select a run and click **Export admission record**. From the repository root pass the saved JSON to the local agent.

```bash
.venv/bin/python scripts/local_admission_agent.py /path/to/workflo-run.json
```

The agent makes one fixed read through the worker ToolGateway and compares canonical policy and request digests against the admission event. It accepts no commands from the file and uses no model or remote service. A nonzero exit means consistency could not be confirmed. Reopen the run from its current history page if it moved during pagination. The export includes at most the latest 100 events. If admission has fallen outside that window the check cannot pass.

This is a local consistency check on unsigned data. It cannot authenticate the source of a record, establish the existence of the commit, verify a claimed run ID or detect a complete rewrite with recomputed digests. An admitted run can remain queued indefinitely without a runner. No application test, guest isolation, teardown or receipt is attested.


## Verify mission retries and restart

Use the first-use setup above. Stop your own local launcher before the restart test. From the repository root run

```bash
source .venv/bin/activate
bash scripts/local_mission_tests.sh
CHROMIUM=/absolute/path/to/chromium python -u scripts/local_restart_journey.py
```

Omit the CHROMIUM assignment for a browser installed by Playwright. The shell script starts a new private PostgreSQL cluster on loopback port 56431, applies migrations, runs the mission and runner tests, then stops that cluster. Pass `tests` as the argument for the full control-plane suite. It prints the private directory containing tests.xml and the test cluster. Keep that directory private and out of Git.

The browser check starts the local services itself, creates two synthetic accounts and admits the current Git HEAD. It discards the first successful inspection response at the browser boundary. Select **Retry inspection** after a lost response to reuse the request key while the panel remains mounted. After navigation or refresh, check existing missions before requesting another inspection.

The check restarts PostgreSQL, Redis, the API, the dashboard and Chromium. It keeps browser cookies in memory and pins the new local certificate. It compares run, mission and activity responses, then verifies project revocation. Compare before.sha256 and after.sha256 in the printed private records directory. Two successful dashboard logins consume two of the five allowed attempts per IP in 300 seconds. Preserve the quota and allow it to expire before repeating.
