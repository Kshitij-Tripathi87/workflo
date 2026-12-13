# Sprint Day 2 · Project to admission record

**LOCAL_INTEGRATION_TESTED · 13 December 2026 · sprint/five-day-product**

Base `cb9901ef032c46f49312d6c28d052ef25a6d759a` · Implementation `e5e2c066733bf6330654ebbf9cd6ebd294e9045d`. This packet follows as evidence only. [Changes](paths.txt) · [Setup](../../LOCAL-WORKSPACE.md) · [Checksums](SHA256SUMS)

## Result

The browser signed in two synthetic accounts. The owner invited the developer, created a project, granted access and pinned a policy. The image digest and pool UUID are synthetic inputs. The Developer submitted the full implementation SHA. The control plane admitted one queued attempt. Identical replay returned the same attempt, a changed request conflicted, and the wrong roles could neither submit nor pin. Removing access blocked subsequent run detail requests.

[Browser export](admission.json) · [Local agent report](inspection.json) · [Journey checkpoints](journey.txt)

The local admission inspector used the existing worker execute_step and ToolGateway for one fixed read of selected record fields, then recomputed two canonical digests. It rejected a changed commit, changed policy digest, missing admission event and a false trust label. These four cases test internal consistency only. Anyone who rewrites the entire unsigned record can recompute the digests. No LLM, source checkout, application QA, guest, teardown or receipt was involved. The runner protocol suite uses test clients. The 50 simultaneous admissions test is a queue test.

## Results

Linux x86_64, Python 3.12, PostgreSQL 16.2, Redis 6.2.14, Node 24, Chromium 158 on loopback TLS. The tested UI build and PostgreSQL tests used the implementation worktree, with no changes to the API, migrations or roles. The journey and worker tests were repeated after commit. GitHub Dashboard CI and Worker Engine CI succeeded at the implementation SHA.

| Check | Exit | Pass | Fail | Skip |
|---|---:|---:|---:|---:|
| [Focused PostgreSQL and workspace suite](postgres.xml) | 0 | 52 | 0 | 0 |
| [Agent, tools and adversarial tests](agent.xml) | 0 | 40 | 0 | 0 |
| [Dashboard preflight](preflight.txt) | 0 | 13 | 0 | 0 |
| Launcher safeguards | 0 | 5 | 0 | 0 |
| [Existing browser smoke checkpoints](smoke.txt) | 0 | 5 | 0 | 0 |
| New browser journey checkpoints, committed rerun | 0 | 9 | 0 | 0 |
| Dashboard lint, strict types and production build | 0 each | 3 | 0 | 0 |
| Standalone inspection of exported record | 0 | 1 | 0 | 0 |

Initial gateway suite had 37 passes and one failure. Two added relative-path tests reproduced the same problem for both file tools. All 40 passed after requiring absolute inputs. The first attempt to reach the launcher across isolated shell networks failed to connect. The browser and launcher subsequently ran together on the same loopback network. JUnit hostnames removed. Pytest reported three warnings in the backend suite and two in the worker suite plus fixture configuration notices. Full backend suite not rerun. No Docker, external ingress, production qualification or SEC04-08 changes. Independent security review and approved KVM host remain pending.

## Commands

From the sprint worktree with Day 1 dependencies. For the browser use a separate private HOME shared by the launcher and client. The checked-in PostgreSQL recipe uses a separate disposable database.

```bash
(cd apps/dashboard && npm run lint && node_modules/.bin/tsc --noEmit --incremental false && NEXT_TELEMETRY_DISABLED=1 npm run build)
node --test apps/dashboard/tests/preflight.test.mjs
.venv/bin/python -m unittest discover -s scripts -p test_local_workflo.py
.venv/bin/ruff check scripts/local_{admission_agent,journey}.py
(cd apps/worker-engine; PYTHONPATH=src ../../.venv/bin/python -m pytest -q tests/test_agent_{runner,tools,adversarial}.py --junitxml=/tmp/agent2.xml)
sed -n '43,61p' docs/pilot/evidence/SPRINT-DAY-1/commands.log | sed 's@--junitxml=/tmp/wfday1.xml@--junitxml=/tmp/day2.xml tests/test_runner_control.py tests/test_workspace_contract.py tests/test_postgres_rls_integration.py@' > /tmp/day2pg.sh
bash /tmp/day2pg.sh >/tmp/d2pg 2>&1; echo exit=$?
mkdir -p /tmp/browser
(cd /tmp/browser && npm install --no-audit --no-fund @sparticuz/chromium@158.0.1 && node --input-type=module -e "import c from '@sparticuz/chromium';console.log(await c.executablePath())")
export HOME=$(mktemp -d) CHROMIUM=/tmp/chromium
.venv/bin/python -u scripts/local_workflo.py
# In another terminal with the same HOME, network and CHROMIUM after readiness
.venv/bin/python -u scripts/local_journey.py
.venv/bin/python scripts/local_admission_agent.py docs/pilot/evidence/SPRINT-DAY-2/admission.json
```

The existing smoke function ran against the same live launcher using its certificate pin and generated owner. On a stopped profile the standalone equivalent is `.venv/bin/python scripts/local_workflo.py --smoke`. Next regenerated two files during build. Only those generated changes were reversed. The next test is application execution on an authorized runner with source and teardown evidence. Production remains NO-GO.
