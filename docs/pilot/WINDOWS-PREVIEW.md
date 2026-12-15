# Workflo Windows Preview 1

## Install

Extract the source installer ZIP to a new folder or use a fresh checkout of the candidate commit. Install Git for Windows, Python 3.12 with the py launcher, and Node 22 or 24 with npm. Setup needs package registry access. In PowerShell from the extracted Workflo folder or checkout root run

```powershell
.\preview.ps1 setup
```

Setup builds the dashboard in apps/dashboard using npm ci, which replaces that checkout's node_modules. It installs Python dependencies in a private virtual environment, then starts a single loopback process serving both the API and static dashboard. The launcher opens a one-use ticket in the default browser. A ticket expires in 60 seconds or when a newer ticket is issued. Use start to open another tab. Session credentials expire on service restart. Use only a trusted local Windows account and trusted local Git checkouts. Access covers the configured repositories' local Git objects, including history.

```powershell
.\preview.ps1 status
.\preview.ps1 stop
.\preview.ps1 start
.\preview.ps1 restart -Repository @('C:\src\workflo','C:\src\my-project')
```

The first setup from Git selects Workflo itself. A ZIP installation prompts for a trusted Git checkout root. You can supply it with the -Repository parameter. Use a standard SHA-1 checkout with an existing commit. Subsequent starts reuse saved checkout roots. Keep the same checkout path to preserve repository identity. Choose a local clone for a GitHub project. Remote GitHub fetch, OAuth and team sharing are unavailable in this profile.

## Rehearse

1. In Projects, name a project and select the configured checkout. Choose Configure manifest checks.
2. For a different checkout use one or more tracked JSON or TOML paths. For Workflo, save a policy containing package.json and apps/control-plane/pyproject.toml on separate lines. Leave the limit at 256 KiB.
3. Check the full commit shown and choose Verify manifests. The saved revision controls the check. Unsaved edits have no effect.
4. Inspect the attempt timeline and file hashes. Expect completed execution, passed manifest checks for well-formed inputs and development trust. Add missing.json to a new policy and repeat. Manifest checks should fail while execution completes.
5. Export the receipt. Record the public key from Settings through a trusted channel. Restart, then open Evidence & Receipts and inspect the earlier run.

Verify the export in a separate process using the independently recorded public key.

```powershell
& "$env:LOCALAPPDATA\WorkfloPreview\venv\Scripts\python.exe" scripts\preview.py verify --file .\receipt.json --public-key "REPLACE_WITH_RECORDED_PUBLIC_KEY"
```

Replace the file and key placeholders. The verifier checks the signed payload. Ignore the export's cached valid flag. The local signer shares the OS account with the checker. This establishes limited integrity only. No guest, VM teardown, independent signer, network isolation proof or production receipt is involved.

An optional local llama.cpp server on 127.0.0.1 port 8080 can be selected with restart -Model followed by the served model ID. Opt in separately on each run. Only category names are sent. A rejected suggestion leaves the original order intact. No tool dispatch, hosted calls or model-based QA verdicts are enabled.

## Recovery and removal

If the tab loses authorization, run start again. Check port 8765 and the rotating preview.log under %LOCALAPPDATA%\WorkfloPreview. This directory also holds config.json, preview.sqlite3 and preview.key. Keep that key private. The next launch marks unfinished work interrupted. Recheck it with a fresh submission. Stop before backup. To uninstall, stop and remove only the preview venv and generated apps/dashboard/out directory. Keep the data directory for recovery.

If preview.key is missing while the database exists, restore the matching key from backup. Never generate a replacement to validate older records. Store backups of the stopped database and key securely. The signer and the operator share a trust boundary.

## Acceptance record

Use the WF-RELEASE-001 acceptance packet for the exact commit tested and the gate decisions. Earlier counts refer to different revisions. This is a single-user development manifest verifier. It cannot run customer application tests, certify isolation or show a shared team workspace.

Record the commit from COMMIT.txt or git rev-parse HEAD. During owner rehearsal record the Windows build, browser, two run IDs, evidence hashes, expected failure, successful recheck and restart outcome. Confirm that a modified export fails verification using the original public key. Retain only synthetic data in shared reports.
