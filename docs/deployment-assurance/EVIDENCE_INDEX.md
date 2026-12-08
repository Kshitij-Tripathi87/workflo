# Assurance stabilization evidence index

[M1 qualification evidence](M1_QUALIFICATION.md) records the newer local
PostgreSQL results, production build, browser smoke and remaining live gates.

## Deployment action M1

Source baseline `d0e1d39385ea86370a53c0d61f18d2ff052c57b0` on `impl/m1-verified-evidence`, with fresh deployment code in the working tree. Historical hashes below describe the earlier files before this update.

- [Local JUnit](m1-local.xml) records 420 passing schema, adapter and signer cases, zero failures or skips. Adapter transport and trust keys are synthetic.
- [API JUnit](m1-api.xml) records nine passes, zero failures and two PostgreSQL skips. Both need `WORKFLO_TEST_POSTGRES_URL`. [CI configuration](../../.github/workflows/control-plane.yml) provisions the non-owner role and runs the PostgreSQL tests.
- Ruff 0.17.5 returned 0 for the deployment modules and tests listed in [CI](../../.github/workflows/control-plane.yml). The export check returned 0 with 33 schemas up to date.
- Dashboard dependency install returned 1 both offline (`ENOTCACHED`) and while trying to fetch registry dependencies (`EACCES`). No browser or build pass is claimed.

Exact local test argument lists and commands from the repository root:

```powershell
rtk proxy 'C:/Users/21330/OneDrive/Documents/Workflo/.venv-m1/Scripts/python.exe' -I -c 'import sys, pathlib; root=pathlib.Path.cwd(); sys.path[:0]=[str(p) for p in [root/"apps/control-plane", root/"worker/src", root/"apps/sandbox-executor/src", *root.glob("packages/*/src")]]; import pytest; raise SystemExit(pytest.main(["packages/workflo-schema/tests","worker/tests/test_deployment_adapter.py","packages/sandbox-isolation/tests","--import-mode=importlib","--basetemp=../.cache-m1/assurance-m1-local","-ra","--junitxml=docs/deployment-assurance/m1-local.xml"]))'
rtk proxy 'C:/Users/21330/OneDrive/Documents/Workflo/.venv-m1/Scripts/python.exe' -I -c 'import sys, pathlib; root=pathlib.Path.cwd(); sys.path[:0]=[str(p) for p in [root/"apps/control-plane", root/"worker/src", root/"apps/sandbox-executor/src", *root.glob("packages/*/src")]]; import pytest; raise SystemExit(pytest.main(["apps/control-plane/tests/test_deployment_assurance_api.py","apps/control-plane/tests/test_deployment_assurance_postgres.py","apps/control-plane/tests/test_m1_verified_evidence_postgres.py","apps/control-plane/tests/test_identity_binding.py","--basetemp=../.cache-m1/assurance-m1-api","-ra","--junitxml=docs/deployment-assurance/m1-api.xml"]))'
rtk proxy ../.venv-m1/Scripts/python.exe -I -c 'import sys, pathlib; root=pathlib.Path.cwd(); sys.path[:0]=[str(p) for p in [root/"apps/control-plane", root/"worker/src", root/"apps/sandbox-executor/src", *root.glob("packages/*/src")]]; import runpy; sys.argv=["export_schemas.py","--check"]; runpy.run_path("packages/workflo-schema/scripts/export_schemas.py",run_name="__main__")'
rtk git diff --check
```

Dashboard install attempts were `rtk proxy npm.cmd ci --offline --no-audit --no-fund` and `rtk proxy npm.cmd ci --ignore-scripts --no-audit --no-fund --fetch-retries=0 --fetch-timeout=5000 --cache ../../.cache-m1/assurance-dashboard-npm` from `apps/dashboard`.

[Acceptance matrix](M1_ACCEPTANCE_MATRIX.md) · [Security results](M1_SECURITY_TEST_RESULTS.md) · [Demonstration runbook](M1_DEMO_RUNBOOK.md)

## Historical contract baseline

Audit date: 8 December 2026 (Asia/Calcutta). Baseline `d0e1d39385ea86370a53c0d61f18d2ff052c57b0`, branch `impl/m1-verified-evidence`. Evidence directory: [2026-12-08](evidence/2026-12-08). Final selected pytest result: **503 passed, 0 failed, 1 skipped**. No assurance 60-test claim, PostgreSQL acceptance or real-host qualification.

## Contract package check

From `org-workflo`, exact executed command:

```powershell
rtk proxy ../.venv-m1/Scripts/python.exe docs/deployment-assurance/evidence/2026-12-08/run_verification.py
```

The harness launches each check using Python `-I`, puts this checkout's source paths first, prints schema origin, and records exact subprocess argv and exit codes in [results JSON](evidence/2026-12-08/results-schema-pinned-trust-pinned-schema-exports.json). It uses existing development dependencies, not a clean dependency install. That JSON captures the first harness revision including the initial temp-path failure. The final harness defaults to the corrected `trust-writable-temp` job; its retained result is below.

| Artifact | Observed result |
| --- | --- |
| [schema-pinned.txt](evidence/2026-12-08/schema-pinned.txt), [JUnit](evidence/2026-12-08/schema-pinned.xml) | 312 passed, 3 warnings, exit 0; origin is org-workflo |
| [schema-exports.txt](evidence/2026-12-08/schema-exports.txt) | `export_schemas.py --check`: 24 schemas up to date, exit 0 |
| [schema-tests.txt](evidence/2026-12-08/schema-tests.txt), [JUnit](evidence/2026-12-08/schema.xml) | Initial 312 passes imported older source checkout; excluded from accepted counts |

Existing tests include full allowed/illegal lifecycle matrix, golden normalized outcomes/canonical digests, enum values, model serialization, receipt-envelope round trip and generated schema compatibility. `evaluate_assurance`, assurance enums and digests remain unavailable.

## Fresh installed public-import check

Executed commands (offline local wheel build/install; exit 0):

```powershell
rtk proxy uv venv ../.cache-m1/assurance-clean --python ../.venv-m1/Scripts/python.exe --no-python-downloads --offline --cache-dir ../.cache-m1/uv
rtk proxy uv pip install --python ../.cache-m1/assurance-clean/Scripts/python.exe --offline --cache-dir ../.cache-m1/uv ./packages/workflo-schema
rtk proxy ../.cache-m1/assurance-clean/Scripts/python.exe -I docs/deployment-assurance/evidence/2026-12-08/check_installed_imports.py
```

[clean-installed-imports.txt](evidence/2026-12-08/clean-installed-imports.txt): 27 module import entries, 416 public exports and five JSON outcome round trips pass. Origin is the fresh venv's `site-packages`; assurance is absent. [check_installed_imports.py](evidence/2026-12-08/check_installed_imports.py) is the reproducible check. [installed-packages.json](evidence/2026-12-08/installed-packages.json) records exact versions.

## Signer and offline trust regression check

```powershell
rtk proxy ../.venv-m1/Scripts/python.exe docs/deployment-assurance/evidence/2026-12-08/run_verification.py trust-writable-temp
```

[trust-writable-temp.txt](evidence/2026-12-08/trust-writable-temp.txt), [JUnit](evidence/2026-12-08/trust-writable-temp.xml), [command/exit JSON](evidence/2026-12-08/results-trust-writable-temp.json): **95 passed**, exit 0, including eight added synthetic M1 signer cases. This command was repeated after replacing the test's use of the publisher's DSSE framing helper with an independent reference.

[trust-pinned.txt](evidence/2026-12-08/trust-pinned.txt) and [initial JUnit](evidence/2026-12-08/trust-pinned.xml) retain complete tracebacks for **23 passed / 64 setup errors**, exit 1. Root cause is inaccessible inherited temp directory, not an observed signature defect. Corrected run sets TMP/TEMP and pytest basetemp under `../.cache-m1/assurance-trust-writable-temp`; assertions/security behavior unchanged.

The original reported signature, duplicate-keyword and validation failures cannot be named or traced without their candidate. Nothing here conclusively labels them pre-existing.

## Worker contracts and control-plane regression checks

```powershell
rtk proxy ../.venv-m1/Scripts/python.exe docs/deployment-assurance/evidence/2026-12-08/run_verification.py worker-contracts control-regression
```

[command/exit JSON](evidence/2026-12-08/results-worker-contracts-control-regression.json) records exact arguments. Harness-selected files:

- Worker: `test_assignment.py`, `test_assignment_v2.py`, `test_m1_assignment.py`, `test_protocol.py`. [Log](evidence/2026-12-08/worker-contracts.txt), [JUnit](evidence/2026-12-08/worker-contracts.xml): **31 passed**, exit 0.
- Control plane: `test_identity_binding.py`, `test_durable_dispatch.py`, `test_run_subresource_authz.py`, `test_inference_gateway.py`, `test_m1_verified_evidence_postgres.py`. [Log](evidence/2026-12-08/control-regression.txt), [JUnit](evidence/2026-12-08/control-regression.xml): **65 passed, 1 skipped**, exit 0. Skip: `test_worker_bundle_and_independent_receipt_publication`, requiring `WORKFLO_TEST_POSTGRES_URL`. Mock/SQLite passes do not close this PostgreSQL gate.

## Repository provenance and source changes

[repository-inventory.json](evidence/2026-12-08/repository-inventory.json) records SHA/branch, candidate-path absence, available branches/history search and screen inventory. [source-sha.txt](evidence/2026-12-08/source-sha.txt) and [initial-status.txt](evidence/2026-12-08/initial-status.txt) retain initial command output; the first status capture includes the evidence directory being created, while pre-write status was clean.

Source addition: [test_m1_signer.py](../../packages/sandbox-isolation/tests/test_m1_signer.py). No production implementation changed. Documentation: [architecture/integration map](../architecture/CURRENT_TO_TARGET_MAP.md) and [status](PILOT_EXECUTION_STATUS.md). Verification scripts and logs live alongside this evidence. Temporary venvs, test keys, receipts and build directories are outside versioned source. No user work was reset/stashed/cleaned.

[SHA256SUMS.json](evidence/2026-12-08/SHA256SUMS.json) binds task artifacts by SHA-256 (excluding itself). Missing original assurance candidate, real PostgreSQL runtime, independent observer producer and authorized acceptance KVM host are explicit unresolved prerequisites.

Final checks: task documentation links and artifact hashes validated; Python syntax parsed; selected JUnit counts checked. Optional `rtk proxy ../.venv-m1/Scripts/python.exe -m ruff check packages/sandbox-isolation/tests/test_m1_signer.py` returned exit 1 (`No module named ruff`), so lint is unavailable, not passed. `git diff --check` returned 0; new task files also received a whitespace check.
