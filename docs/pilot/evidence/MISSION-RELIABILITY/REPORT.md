# Mission reliability · 14 December 2026

Local integration on Linux x86_64. Production remains NO-GO.

Base `5326440b88e1cf3321b7787eaa884ec7dcf9ea96`. Tested implementation `caf295d72166e7781c2ceee9a38a2248e9924c47` on draft PR #131. Some commands started against the matching working files before commit. The final browser admission uses the committed HEAD. The subsequent packet commit changes documentation only.

## What changed

Five concurrent requests for a single inspection used to reach the unique constraint together. The new test reproduced PostgreSQL UniqueViolationError on the base. A project and key scoped transaction lock now serializes duplicates. The winner publishes a private, complete evidence file using atomic rename. A file write failure returns 503, removes temporary output and rolls back the transaction for retry. The panel retains its request key for a manual retry until success or unmount.

A separate test provisions twelve synthetic accounts in two groups of six, each with Owner, Admin, Lead, Reviewer and two Developers. It checks concurrent reads, Developer-only mission creation/replay, and denial of foreign mission and activity reads under both scopes. Login addresses in that test are simulated ASGI peers. The runner suite separately uses fifty concurrent loopback HTTP submissions without retries. Runner protocol tests simulate runner and host messages.

## Reproduction

Use the [local setup](../../LOCAL-WORKSPACE.md) and the exact implementation above. The run used Python 3.12.16, pytest 9.2.0, pgserver 0.1.4, redislite 6.2.912183, Node 24.24.0, Chromium 158.0.8127.0 and Playwright 1.62.0. Existing local launcher venv and dashboard node_modules were reused. A separate test venv added requests 2.34.2 and pytest-json-report 1.5.0. For this environment the browser came from npm install --no-audit --no-fund @sparticuz/chromium@158.0.1 in a temporary directory. Set CHROMIUM to the extracted binary or use the documented Playwright install.

Run from the repository root with the launcher environment activated. The following commands reproduce the checks. Use a new temporary directory for local XML outputs.

```bash
set -e
out=$(mktemp -d)
bash scripts/local_mission_tests.sh tests
export PYTHONPATH=$(PYTHONPATH=scripts python -c 'from local_workflo import ENV; print(ENV["PYTHONPATH"])')
python -m pytest -q scripts/test_local_workflo.py apps/worker-engine/tests/test_mission.py --junitxml="$out/launcher.xml"
python -m pytest -q packages/workflo-schema/tests --tb=short --junitxml="$out/schema.xml"
(
  export PYTHONPATH=$PWD/packages/probe-engine/src:$PWD/workflo-ai-integration/src:$PYTHONPATH
  python -m pip install requests==2.34.2 pytest-json-report==1.5.0
  python -m pytest -q apps/worker-engine/tests --tb=short --junitxml="$out/worker.xml"
)
(cd packages/contracts && npm install --workspaces=false --no-package-lock --no-fund --no-audit --ignore-scripts && npm test)
(cd apps/dashboard && NEXT_TELEMETRY_DISABLED=1 npm run build && npm run lint && node_modules/.bin/tsc --noEmit --incremental false)
ruff check apps/control-plane/app/services/agent_mission_service.py apps/control-plane/tests/test_agent_missions.py scripts/local_journey.py scripts/local_restart_journey.py
(cd docs/pilot/evidence/SPRINT-DAY-3 && sha256sum -c SHA256SUMS)
python -u scripts/local_restart_journey.py
```

## Final local results

| Check | Exit | Passed | Failed | Skipped |
|---|---:|---:|---:|---:|
| Control plane with live PostgreSQL, including 8 mission tests | 0 | 270 | 0 | 0 |
| Worker engine | 0 | 254 | 0 | 0 |
| Python schema | 0 | 315 | 0 | 0 |
| TypeScript contracts | 0 | 59 | 0 | 0 |
| Launcher and focused mission checks | 0 | 47 | 0 | 0 |
| Browser journey checkpoints including both launches | 0 | 14 | 0 | 0 |
| Day 3 SHA256SUMS including activity.jsonl | 0 | 13 | 0 | 0 |

The 47 focused checks include 41 from the worker suite. Counting those once gives 904 tests. Browser checkpoints and file checks are separate. Dashboard build, lint, strict type check and targeted Ruff all exited 0. JUnit files omit machine names and replace parameter values with case numbers. Pytest reported dependency deprecations and collection warnings. The worker suite includes mocked model tests and local fixture execution.

The final browser journey used the real dashboard and API with startup guards, PostgreSQL and Redis. The two hash files summarize sorted JSON responses including status codes for run, mission and activity before and after graceful restart. They matched. Raw session cookies and private workspace contents are excluded.

## Failed attempts and limits

- The initial regression run omitted the worker import path and returned 503. With the correct path, the new concurrency test failed on the base with a duplicate key. Raising cancellation inside middleware produced a no-response error. The final interruption test cancels an in-flight client task after the service enters inspection. A grant setup run failed after test database passwords were separated. The script now uses the schema owner's own password for grants.
- Worker collection initially lacked the AI integration and probe source paths. Once those were present, 240 tests passed and 14 failed without requests and the pytest JSON reporter. The corrected environment passed the full suite.
- Earlier browser checks omitted activity pagination, lost the confirmation handler after relaunch and then hit the shared login quota. The final check used the allowed activity route and restored confirmation handling. Redis was preserved and the earlier login attempts aged out.
- This proves admission inspection, local retry and graceful restart. There is no atomic commit across the filesystem and PostgreSQL. A hard crash could leave orphaned files. Abrupt termination, production ingress, real guest execution, independent teardown, signed receipts, installer qualification and independent review remain open. No merge or deployment.
