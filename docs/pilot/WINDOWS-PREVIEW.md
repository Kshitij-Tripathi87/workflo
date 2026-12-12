# Workflo Windows Preview 1

## Install

Use a fresh Git checkout of the task branch. Install Git for Windows, Python 3.11–3.13 with the py launcher, and Node 22 or 24 with npm. Setup needs package registry access. In PowerShell from the checkout root run

```powershell
.\preview.ps1 setup
```

Setup builds the dashboard in apps/dashboard using npm ci, which replaces that checkout's node_modules. It installs Python dependencies in a private virtual environment, then starts a single loopback process serving both the API and static dashboard. The launcher opens a session in the default browser. Use start to open another tab. Session credentials expire on service restart. Use only a trusted local Windows account and trusted local Git checkouts. Access covers the configured repositories' local Git objects, including history.

```powershell
.\preview.ps1 status
.\preview.ps1 stop
.\preview.ps1 start
.\preview.ps1 restart -Repository @('C:\src\workflo','C:\src\my-project')
```

The first setup selects Workflo itself. Subsequent starts reuse saved checkout roots. Keep the same checkout path to preserve repository identity. Choose a local clone for a GitHub project. Remote GitHub fetch, OAuth and team sharing are unavailable in this profile.

## Rehearse

1. In Projects, name a project and select Workflo. Choose Configure verification.
2. Save a policy containing package.json and apps/control-plane/pyproject.toml on separate lines. Leave the limit at 256 KiB.
3. Check the full commit shown and start verification. The saved revision controls the check. Unsaved edits have no effect.
4. Inspect the attempt timeline and file hashes. Expect completed execution, passed QA for well-formed inputs and development trust. Add missing.json to a new policy and repeat. QA should fail while execution completes.
5. Export the receipt. Record the public key from Settings through a trusted channel. Restart, then open Evidence & Receipts and inspect the earlier run.

Verify the export in a separate process using the independently recorded public key.

```powershell
& "$env:LOCALAPPDATA\WorkfloPreview\venv\Scripts\python.exe" scripts\preview.py verify --file .\receipt.json --public-key <recorded-public-key>
```

Replace the file and key placeholders. The verifier checks the signed payload. Ignore the export's cached valid flag. The local signer shares the OS account with the checker. This establishes limited integrity only. No guest, VM teardown, independent signer, network isolation proof or production receipt is involved.

An optional local llama.cpp server on 127.0.0.1 port 8080 can be selected with restart -Model followed by the served model ID. Opt in separately on each run. Only category names are sent. A rejected suggestion leaves the original order intact. No tool dispatch, hosted calls or model-based QA verdicts are enabled.

## Recovery and removal

If the tab loses authorization, run start again. Check port 8765 and the rotating preview.log under %LOCALAPPDATA%\WorkfloPreview. This directory also holds config.json, preview.sqlite3 and preview.key. Keep that key private. The next launch marks unfinished work interrupted. Recheck it with a fresh submission. Stop before backup. To uninstall, stop and remove only the preview venv and generated apps/dashboard/out directory. Keep the data directory for recovery.

## Engineering handoff

Base 7fab4af59ede328a20a60960d9d367694ac196af on pilot/windows-verification-preview. See the PR commit and Files changed for result SHA and paths. Scope and target contracts are in SYSTEM-DESIGN-REBASELINE-V2.md. Status is LOCAL_INTEGRATION_TESTED on Linux. One writer. No paid provider calls or reserve use.

| Check | Result |
|---|---|
| npm ci, WORKFLO_PREVIEW=1 npm run build, npm run lint, tsc --noEmit --incremental false in apps/dashboard | Exit 0 each |
| PYTHONPATH=apps/control-plane:packages/workflo-schema/src python -m pytest --noconftest -q apps/control-plane/tests/test_preview.py | Exit 0, 4 passed, 0 failed or skipped. Isolated preview suite without the V1 database fixture. |
| PYTHONPATH=packages/workflo-schema/src:apps/worker-engine/src:packages/workflo-utils/src:packages/probe-engine/src:workflo-ai-integration/src python -m pytest -q apps/worker-engine/tests/test_llamacpp_runtime.py | Exit 0, 9 passed, 0 failed or skipped. Runtime fixtures only. |
| Chromium, Python 3.12 clean venv, temporary operator directory | Exit 0. Create, policy, run, export, verify, restart, inspect saved state, eight screens at 1440 and 390 px, stop. Browser launch intercepted for automation. |
| Native Windows, live model, full V1 regression, PostgreSQL tenant isolation, real KVM, independent review and network-disabled verification | Not run locally |

The initial browser run exposed a restart bind failure. The launcher now waits for shutdown and permits POSIX socket reuse. The repeated rehearsal passed. Local rehearsal SHA-256 values for the generated dashboard index and exported development receipt follow. Timestamps, generated keys and build IDs vary on rerun.

- apps/dashboard/out/index.html — e9742114a9db2ed4cd679f82822c03690a96ae39a393f4fa285bff7313573052
- receipt.json — ac1625bd7ef1fa745bfe4abdabc1e64df2679bef8ffdd89b7c7647ad0f843acc

The next gate is native Windows installation and independent review of local authorization and signing. The strict runner and M1 API remain separate milestones.
