# Shared QA clients · 14 December 2026

Local integration on Linux x86_64. Base `03b48177c199ee5e3217f1b03f4c436d351d7e45`. Implementation `a6c7556f29a4fa9d30c2dd18cbaa82cd07199edb`. Draft #138. Production NO-GO.

## Shared project commands

Use the Python CLI from this checkout. Set WORKFLO_SHARED_ORIGIN to the trusted control-plane HTTPS origin. Supply a short-lived user access token for that origin through WORKFLO_SHARED_TOKEN in the process environment. The CLI requires an existing token and does not refresh it. Use --ca for a private CA. Supply the organization and project UUIDs from your workspace. The example uses Bash and assumes an installed CLI.

```bash
shared=(workflo shared --org "$ORG_ID" --project "$PROJECT_ID")
key=$(python -c 'import uuid; print(uuid.uuid4())')
commit=$(git rev-parse HEAD)
"${shared[@]}" submit --commit "$commit" --key "$key"
# Set RUN_ID from the admission response.
"${shared[@]}" status "$RUN_ID"
"${shared[@]}" evidence "$RUN_ID"
"${shared[@]}" cancel "$RUN_ID"
```

Submit as a Developer with a project grant. Verify the project repository matches your local checkout. Reuse the key and commit after a lost response. The CLI retrieves the pinned policy, checks its digest and submits a v2 admission. Status returns the dashboard detail, including the latest 100 events. Evidence returns run detail and inspection mission references. Treat them as development evidence. The API authorizes cancellation for the submitter, Owner or Admin. Queued runs become withdrawn immediately. A leased run waits for host teardown. The dashboard refreshes active detail every five seconds.

## Reproduce the checks

Use Python 3.12.16 and the [launcher setup](../../LOCAL-WORKSPACE.md) with Node 24, a clean private test account, PostgreSQL and Redis from the launcher environment and a compatible Chromium. Install the Python CLI dependencies from the repository’s CLI workflow. The local run reused the existing launcher virtual environment, dashboard dependencies and Chromium from @sparticuz/chromium 158.0.1. Run from the repository root. Set CHROMIUM to the executable path when using an external browser.

```bash
source .venv/bin/activate
export PYTHONPATH=$PWD/apps/workflo-cli/src:$PWD/packages/cortex-auth/src:$PWD/packages/probe-engine/src:$PWD/packages/sandbox-runtime/src:$PWD/supervisor/src:$(PYTHONPATH=scripts python -c 'from local_workflo import ENV; print(ENV["PYTHONPATH"])')
bash scripts/local_mission_tests.sh tests
env -u ALL_PROXY -u all_proxy python -m pytest -q apps/workflo-cli/tests --tb=short
(cd apps/dashboard && NEXT_TELEMETRY_DISABLED=1 npm run build && npm run lint && node_modules/.bin/tsc --noEmit --incremental false)
WORKFLO_TEST_SHARED_CLI=1 python -u scripts/local_restart_journey.py
```

The integration test uses synthetic accounts and a separate direct loopback login for the CLI. The browser uses the trusted proxy. The CLI enters through the Click command group in a subprocess. Private logs, local keys and test credentials stay outside Git.

| Suite | Exit | Passed | Failed | Skipped |
|---|---:|---:|---:|---:|
| Control plane, including live PostgreSQL | 0 | 271 | 0 | 0 |
| Python CLI | 0 | 170 | 0 | 0 |
| Browser checkpoints | 0 | 18 | 0 | 0 |

The working files were tested before commit. Dashboard build, lint and strict TypeScript checks exited 0. Python suites reported warnings. The initial CLI run hit an unsupported SOCKS proxy in two legacy tests. The regression run omitted that ambient proxy for the local test command. The initial browser assertion selected a hidden policy digest. The corrected check locates the visible development evidence.

Two real admissions used the same API and project. Browser and CLI readbacks matched. Both cancellations happened while queued. Active cancellation through teardown uses a simulated runner and host in PostgreSQL tests. Docker host qualification, source execution, real pass/failure/cancellation, independent teardown and trusted receipts remain blocked. See the [implementation work order](../../SHARED-QA-WORK-ORDER.md).

The browser journey repeated on the committed implementation with exit 0 and all 18 checkpoints passing. The admission export identified the implementation SHA. The pre-restart and post-restart response digests both equal `513671d11179ef23266de7e178635a80b1cefc91753691c31ca4bdc5e873e4c8`.

## Runner handoff and final regression

Tested commit `22dd78984d6c4c2d541586eee367a622b4b2bcbc` on the same Linux x86_64 launcher environment. The serving loop now requires an independently configured organization UUID and policy digest. The digest binds the repository, pool, image, profile and limits. Never derive these local pins from the incoming claim. The first heartbeat checks the current lease before handoff. The handler must start at sequence two and keep renewing during work. A cancellation response prevents handoff. Neither this check nor runner request authentication verifies a signature on assignment contents.

| Command | Exit | Passed | Failed | Skipped |
|---|---:|---:|---:|---:|
| `bash scripts/local_mission_tests.sh tests` | 0 | 274 | 0 | 0 |
| `env -u ALL_PROXY -u all_proxy python -m pytest -q apps/workflo-cli/tests --tb=short` | 0 | 170 | 0 | 0 |
| `WORKFLO_TEST_SHARED_CLI=1 python -u scripts/local_restart_journey.py` | 0 | 18 | 0 | 0 |

The 13 runner-control cases are included in the 274. The focused command `bash scripts/local_mission_tests.sh tests/test_runner_control.py` also passed on the matching working files (exit 0, 13 passed, 0 failed, 0 skipped). Before implementation on `8b0dc08dbf5273b6ae06ba4a7568dd71b32083f0` plus the initial two tests, adding `-k 'handoff or serve_does'` yielded exit 1, 0 passed, 2 failed, 0 skipped and 10 deselected. The final tests cover mismatched local pins, replay, cancellation and a successful next heartbeat with simulated runner clients against the live PostgreSQL control plane. Backend and CLI emitted four and one warnings respectively. Browser checkpoints match journey.txt. The execution and release gates above remain open.
