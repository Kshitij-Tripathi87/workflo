# WF-RELEASE-001 · Windows manifest verification pilot

12 December 2026 · Draft PR [#125](https://github.com/Kshitij-Tripathi87/workflo/pull/125) · HOLD for owner acceptance. No merge, release or deployment.

## Native installers · 12 December 2026

This section supersedes the source ZIP installation instructions for desktop users. The earlier source build remains archived below. Pinned parent aba3836c1ffcb39a064c4d3269f24f15dbccb349. Both native installers and all native results use **dfdd12c5a1f0ca11ccd1d3c0e439eb2ca817de90**. [Build and acceptance jobs](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/48949312539) · [Pinned commands](https://github.com/Kshitij-Tripathi87/workflo/blob/dfdd12c5a1f0ca11ccd1d3c0e439eb2ca817de90/.github/workflows/desktop.yml).

| File | SHA-256 |
|---|---|
| Workflo-Setup-x64.exe | `0d6e0d87c5bed50f16989c08d37885565704cdf9727ed51f5169589b8b9a1803` |
| Workflo-arm64.dmg | `77628f5a4637d6ecf140457e69f661328afd2e526802b0c12734ef63b6230f25` |

The downloaded files matched the native job hashes. Each includes Python and the built dashboard. Install Git first. Use only trusted synthetic checkouts. Close an existing preview service before switching packages. Back up stopped state before an upgrade.

- Windows x64. Run the per-user EXE, then open Workflo Pilot from Start. Use Windows Settings to uninstall.
- Apple silicon. Open the DMG, drag Workflo into Applications, eject the disk and open the app. Intel Macs are untested. Remove the stopped app from Applications to uninstall.
- Select a trusted Git checkout root. Workflo opens its loopback dashboard in the browser. Follow the [manifest rehearsal](WINDOWS-PREVIEW.md#rehearse). Reopen the app to choose Open or Stop (Yes or No on Windows). Stop and relaunch to select another checkout. Closing the browser alone leaves the service running.
- Uninstall preserves local records and the development key in %LOCALAPPDATA%\\WorkfloPreview on Windows or ~/.local/share/WorkfloPreview on macOS. Keep backups private.

No Windows publisher certificate or Apple Developer ID and notarization. Desktop policies may block opening these downloads. Do not bypass platform protections. Interactive folder selection, default browser associations, downloaded-file quarantine and owner sign-off remain NOT_RUN. No public release. PyInstaller reported Windows warnings for tzdata and api-ms-win-core-path-l1-1-0.dll. The installed flow passed on the tested image.

### Native package ledger

Python 3.12.10, Node 22, PyInstaller 6.16.0. CI installed the Windows EXE silently and verified removal. macOS mounted and verified the DMG, copied the app and detached the image before testing. Both ran the installed executable with command arguments and a captured browser handoff. The API suite ran from the matching source checkout. See the linked workflow for paths and setup. Counts are pass/fail/skip.

| Environment | Command | Exit | P/F/S |
|---|---|---:|---|
| Windows Server 2022 x64, Edge | `python -u scripts/preview_launcher_browser.py --desktop "$app\Workflo.exe" --chromium "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"` | 0 | 1/0/0 |
| macOS 15.8.3 arm64, Chrome | `python -u scripts/preview_launcher_browser.py --desktop "$RUNNER_TEMP/Workflo.app/Contents/MacOS/Workflo" --chromium "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"` | 0 | 1/0/0 |
| Windows and macOS separately, PYTHONPATH includes apps/control-plane and packages/workflo-schema/src | `python -m pytest --noconftest -q apps/control-plane/tests/test_preview.py` | 0 each | 16/0/0 each |
| Linux x86_64 Python 3.12.16 | `PYTHONPATH=apps/control-plane:packages/workflo-schema/src python -m pytest --noconftest -q apps/control-plane/tests/test_preview.py` | 0 | 16/0/0 |
| Linux x86_64 Chromium 158 | `python scripts/preview_launcher_browser.py --chromium /tmp/chromium` | 0 | 1/0/0 |
| Linux x86_64 Python 3.12.16, candidate plus test-only harness in this documentation commit | `python scripts/test_desktop.py` | 0 | 5/0/0 |

The last row tests controller choices with simulated dialogs. It provides no interactive desktop acceptance.

## Historical source ZIP scope

- Branch `pilot/windows-verification-preview`, base main `7fab4af59ede328a20a60960d9d367694ac196af`
- Initial head `18d7f5075c3fa03eb477646dcd3d2eb172c2a32a`
- Candidate `38a51cbb682c72fca3bdf897bf9c4cc28efba6ab` for every result below unless a different revision is explicitly given. Subsequent documentation commits are outside this build.
- One operator, local SQLite, trusted Git checkout, committed JSON/TOML size, encoding and syntax checks. No customer code or test suite runs. A valid development signature can accompany a failed manifest check.

## Reproduce the installer

In a fresh clone with the PR branch fetched, run the following commands. Both builds read tracked Git objects. Verify the SHA-256 before extraction.

```powershell
git checkout --detach 38a51cbb682c72fca3bdf897bf9c4cc28efba6ab
python scripts/package_preview.py Workflo-Windows-38a51cbb.zip
Get-FileHash Workflo-Windows-38a51cbb.zip -Algorithm SHA256
Expand-Archive Workflo-Windows-38a51cbb.zip -DestinationPath .\candidate
Set-Location .\candidate\Workflo
.\preview.ps1 setup -Repository 'C:\src\trusted-synthetic-checkout'
```

Windows and supplied ZIP SHA-256 `303ad8ed850c0cfc38e7b43dfa3334ad175588e170b79d49e470b0c24d0715ac`. Linux native ZIP SHA-256 `fe3458888281016e641a59eb370865ea25ae319a3833752d7d33d842a4fa2f07`. Use an existing trusted test checkout with a commit. See [setup and recovery](WINDOWS-PREVIEW.md). This source installer requires Git, Python 3.12 with py, Node 22 or 24, npm, package registry access and permission to run the reviewed PowerShell script. No signed MSI or offline installation. Python zipfile records an OS byte for each central directory entry. Setting only that byte to Windows (0) in the Linux archive reproduced the exact Windows runner hash for the supplied ZIP. The file contents are identical. Rebuild on Windows for the distributed hash. Installed dependency trees and Next output have no byte identity claim.

## Test ledger

P/F/S = passed, failed, skipped. Counts represent tests for pytest, scenarios for browser and trial suites, and command checks for build tools. Each row stands alone. Never sum platform reruns. Linux x86_64, Python 3.12.16, pytest 9.2.0, Node 24.24.0, npm 11.21.3, Git 2.56.1, Chromium 158.0.8127.0. Historical snapshots were extracted from Git. Candidate Linux tests used the extracted installer.

Exact Linux suite command for all four rows

```sh
PYTHONPATH=apps/control-plane:packages/workflo-schema/src python -m pytest --noconftest -q apps/control-plane/tests/test_preview.py
```

| Commit | Exit | P/F/S |
|---|---:|---|
| 90bbaced15d67449b0e54124dd18cde7aad0d058 | 0 | 4/0/0 |
| c982329eb14d3b4d65a42bb98e1876cf411f2265 | 0 | 4/0/0 |
| 18d7f5075c3fa03eb477646dcd3d2eb172c2a32a | 0 | 12/0/0 |
| 38a51cbb682c72fca3bdf897bf9c4cc28efba6ab | 0 | 16/0/0 |

Original PR tree `f72163431f43c3f90d277f9627ed56d4ebdb5910` belongs to 90bbaced. The later trial included uncommitted tests subsequently present at 18d7f507. Four more cases now cover browser tickets, missing key recovery, checkout removal and inconclusive source failures. Linux emitted two deprecation warnings.

| Linux command | Exit | P/F/S |
|---|---:|---|
| `python scripts/package_preview.py /mnt/data/Workflo-Windows-Pilot-38a51cbb.zip` | 0 | 1/0/0 |
| `python scripts/package_preview.py /tmp/rebuild.zip` | 0 | 1/0/0 |
| `cmp /mnt/data/Workflo-Windows-Pilot-38a51cbb.zip /tmp/rebuild.zip` | 0 | 1/0/0 |
| `npm --prefix apps/dashboard ci --no-audit --no-fund` | 0 | 1/0/0 |
| `WORKFLO_PREVIEW=1 NEXT_TELEMETRY_DISABLED=1 npm --prefix apps/dashboard run build` | 0 | 1/0/0 |
| `npm --prefix apps/dashboard run lint` | 0 | 1/0/0 |
| `apps/dashboard/node_modules/.bin/tsc -p apps/dashboard --noEmit --incremental false` | 0 | 1/0/0 |
| `python scripts/preview_launcher_browser.py --chromium /tmp/chromium` | 0 | 1/0/0 |
| `python scripts/preview_enterprise_browser.py --chromium /tmp/chromium --output /tmp/p-ui` | 0 | 13/0/0 |
| `python scripts/preview_enterprise_trial.py --seed 140126` before static build | 1 | 0/1/0 |
| Same trial command after static build | 0 | 1/0/0 |

The early trial stopped at missing apps/dashboard/out before any user scenario. Build first. npm issued peer dependency warnings. Test drivers additionally use Playwright, pytest and httpx. The browser trial uses seed 20261212 and 12 separate synthetic contexts. Seven valid and five invalid cases matched expectation. The lead initially saw no team runs and recreated the cases under its own identity to filter five failures. The API trial checked 24 local receipts across 12 operators after app recreation. The standard launcher accepted **1 of 12** immediately and returned **11 busy**. All 12 completed only with explicit retries. Historical bursts admitted 4/36 immediately. No durable admission or 50-submission acceptance.

## Native Windows automation · PASSED

[Windows job and logs](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/48948180996/job/150548868411) · Microsoft Windows Server 2022, Python 3.12.10, Node 22.23.5, Edge headless. The workflow checked out the candidate directly. All commands below ran with exit 0. The API suite reported one Starlette deprecation warning.

| PowerShell command | Exit | P/F/S |
|---|---:|---|
| `python scripts/package_preview.py "$env:RUNNER_TEMP\pilot.zip"` | 0 | 1/0/0 |
| `python -u scripts/preview_launcher_browser.py --chromium "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"` | 0 | 1/0/0 |
| `python -m pytest --noconftest -q apps/control-plane/tests/test_preview.py` with PYTHONPATH set to `apps/control-plane;packages/workflo-schema/src` | 0 | 16/0/0 |

The last two commands ran in the expanded Workflo folder. The browser driver invoked preview.ps1 setup, restart and stop against a synthetic checkout and fresh temporary LOCALAPPDATA. It redirected the browser handoff into Edge automation. It exercised project lifecycle, invalid policy input, two exact commits, failure followed by success, CLI export verification, session revocation and persistence of both results. Eight screens at 320, 390, 768, 1024, 1440 and 1920 pixels passed horizontal overflow checks with zero uncaught page errors. This does not prove visual quality, desktop file associations, a reboot or owner sign-off.

Earlier [workflow check](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/48947577935) at `5a1d413b88c23fc9613fcfad556f49c87c39aa63` used the same Windows environment and pytest command from checkout (exit 0, 12/0/0). The same browser command without -u ran from checkout (exit 0, 1/0/0). Only the later job tested the ZIP.

## Boundary review and decision

Developer review only. No independent security approval.

- The loopback service checks Host and supplied Origin. Clients without Origin still need authorization for protected API calls. The launch fragment contains a one-use ticket with a 60-second lifetime. The browser exchanges it for a session kept in session storage. Restart invalidates old sessions. Local OS access and browser extensions remain trusted.
- Explicit Git metadata prevents fallback to a parent checkout after removal. Full commit IDs bind checks to committed objects. Unsaved edits are excluded. Use trusted local repositories only. Git configuration, object storage and the account itself remain outside isolation.
- Direct key and database symlinks are rejected. A missing private key with an existing database stops startup. Restore the matching stopped database and key from secure backup. The operator can access both. There is no external trust anchor or OS sandbox.
- Verification requires the recorded public key. The CLI accepts the intact export and rejects a different key, duplicate JSON field and changed signed result. The cached valid flag alone proves nothing.
- Interrupted work, local storage errors and missing source must remain visible. Never interpret an interrupted or inconclusive run as passing.

## Owner record · NOT_RUN

On a clean target desktop, record the Windows build, browser, operator, package hash and time. Follow the setup and rehearsal section in docs/pilot/WINDOWS-PREVIEW.md. Use the actual default browser. Save two run IDs, exact commit, policy revisions and export hashes. Verify one valid and one deliberately altered copy in a separate process. Restart and confirm both runs persist and the old session fails. Record the result and any support incident before sign-off. Stop if setup, session enforcement, tamper rejection or persistence fails, or a critical security issue remains open.

Shared beta and production remain blocked. WF-RELEASE-002 requires real identity and RBAC, PostgreSQL non-owner RLS proof, durable leases and fencing, cancellation and recovery, approved customer checks on real isolated runners, independent teardown, verification and signing, governed inference, operational recovery, provenance and independent security review. No strict Firecracker/KVM, live inference or shared load acceptance was run here.
