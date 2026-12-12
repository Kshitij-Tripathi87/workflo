# Enterprise lead trial · 12 December 2026

**Decision** — Suitable for a supervised demonstration by one operator. Defer a shared enterprise rollout. A lead cannot see a team's work, and the standard launcher returned a busy response to 32 of 36 simultaneous submissions across three bursts.

Tested Workflo 90bbaced15d67449b0e54124dd18cde7aad0d058 on Linux x86_64 using Python 3.12, a fresh preview virtual environment and the production Next.js static export. All inputs were synthetic. No provider spending. Status LOCAL_INTEGRATION_TESTED.

## Observations

| Seed | First QA pass / fail | Passed on recheck | Standard launcher immediate / busy | Completed after retry | Initial median / max ms¹ |
|---|---|---|---|---|---|
| 20261212 | 7 / 5 | 12 | 1 / 11 | 12 | 277 / 635 |
| 66173 | 7 / 5 | 12 | 2 / 10 | 12 | 398 / 863 |
| 80421 | 7 / 5 | 12 | 1 / 11 | 12 | 330.5 / 958 |

¹ From simultaneous submission to observed completion in the owner harness, including polling. The harness starts 12 application instances against one SQLite file, each with its own owner, token, port and execution lock. These times cannot predict shared service throughput. [Per-run observations](observations.csv) record timings and IDs. The standard launcher was measured separately with a single operator. Retries were performed by the script.

Each seed assigns seven valid cases, two malformed JSON files, one malformed TOML file, one missing file and one oversized file across six departments. The profile checks manifest presence, size, UTF-8 and syntax only. Every first result matched the expected class. Rechecks used a repaired commit and a policy change from 64 to 256 KiB, so they do not isolate the effect of either change.

Across 36 owner scenarios, an exact replay created no extra run. Changed-body reuse and obsolete policy submissions returned 409. Each owner was denied access to the next owner's run and could not add a policy to that project. Wrong tokens and retired sessions were rejected. All 72 local signatures verified against the configured development public key, and all 72 records still verified after recreating the apps. No independent signer, production isolation or enterprise login was exercised.

## Browser rehearsal

Twelve separate Chromium contexts each created a project, saved a policy, submitted the first commit and opened evidence. The separate lead context initially saw zero projects. To evaluate the reporting UI we recreated the twelve projects under that lead and ran the same checks. The failure filter returned exactly five rows. Screenshots below come from that rehearsal, with separately generated IDs.

![Lead-owned synthetic projects](lead.png)

![Malformed JSON with completed execution and failed QA](failure.png)

## Before a team rollout

1. Introduce authenticated workspace membership and a read-only lead role. Prove a lead can review permitted team results without accessing another workspace.
2. Add durable bounded queueing or explicit backpressure with a retry action. Rehearse 12 submissions against one service and verify exactly one terminal record per accepted request.
3. Rehearse a native Windows installation and an authorized isolated application test. PostgreSQL tenant enforcement, live inference, KVM teardown and independent receipt acceptance remain open.

## Reproduce in a dedicated Linux checkout

Use Python 3.12, Git and Node 22 or 24. Leave port 8765 free. Both scripts use disposable local data. The browser script needs Playwright and a working Chromium executable. Replace the example binary path as needed.

```bash
python -m venv .trial-env
.trial-env/bin/python -m pip install -r scripts/preview-requirements.txt playwright
npm --prefix apps/dashboard ci --no-audit --no-fund
WORKFLO_PREVIEW=1 npm --prefix apps/dashboard run build
.trial-env/bin/python scripts/preview_enterprise_trial.py --seed 20261212
.trial-env/bin/python scripts/preview_enterprise_browser.py --chromium /usr/bin/chromium --output /tmp/workflo-screens
ruff check scripts/preview_enterprise*.py
```

Install, build, all three API trials, Chromium rehearsal and Ruff exited 0. No trial assertions were skipped. Seeds reproduce the scenario mix. Timestamps, IDs and concurrency results vary.

## Follow-up browser and recovery checks

The follow-up started from c982329eb14d3b4d65a42bb98e1876cf411f2265. The expanded 12-test suite and launcher rehearsal were committed at 18d7f5075c3fa03eb477646dcd3d2eb172c2a32a. See the WF-RELEASE-001 acceptance packet for the pinned reruns. The separate GPT browser could not connect to the workspace loopback address. The following checks used Chromium in the same Linux environment as the application. No Windows or production acceptance is implied.

| Check | Observed result |
|---|---|
| Preview API suite | 12 passed, 0 failed, 0 skipped, 3 warnings. Includes 27-run pagination, archive and restore, malformed policies, exclusion of uncommitted edits and simulated task interruption. |
| Browser owner rehearsal | 12 isolated browser contexts gave the expected 7 QA passes and 5 QA failures. A separate lead saw no team records. Recreated lead-owned data returned 5 failed rows. |
| Additional synthetic trial, seed 71891 | 12 owners completed both revisions and 24 local signatures verified. Standard launcher accepted 2 of 12 simultaneous submissions immediately. All 10 busy requests needed explicit retries. |
| Launcher and dashboard | Created, renamed, archived and restored a project. Rejected YAML. Confirmed malformed JSON failed QA and a repaired commit passed. Restart rejected the old session and preserved both results. |
| Receipt export | Separate CLI process accepted the valid download and rejected a wrong public key and altered QA. The key came from the temporary test installation. |
| Responsive navigation | Eight sections at widths 320, 390, 768, 1024, 1440 and 1920 px. No document overflow, application error banner or uncaught browser error during navigation. |
| Dashboard lint and TypeScript | Both exited 0. |

Repeat the launcher rehearsal from the repository root after building the preview. Use a Python environment with preview dependencies and Playwright. The helper intercepts the default browser launch in a temporary directory. It starts and stops a real preview service.

```bash
python scripts/preview_launcher_browser.py --chromium /path/to/chromium
PYTHONPATH=apps/control-plane:packages/workflo-schema/src python -m pytest --noconftest -q apps/control-plane/tests/test_preview.py
```

The API suite requires pytest and httpx. It runs separately from the V1 database fixtures. Interrupted work is simulated by raising an exception after the running state is stored. This does not measure recovery from power loss.
