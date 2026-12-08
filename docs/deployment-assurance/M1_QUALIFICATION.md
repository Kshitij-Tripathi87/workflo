# M1 qualification evidence

Recorded against the working tree based on `impl/m1-verified-evidence` at
`d0e1d39385ea86370a53c0d61f18d2ff052c57b0`.

| Gate | Verified in this workspace | Remaining qualification |
| --- | --- | --- |
| Image QA provenance | A separate producer binds signed QA to the exact OCI manifest, contract-pinned suite, report digest and action. Tests cover altered manifests, platform indexes, unrelated-image evidence and invalid receipt inputs. | Execute the approved suite against the real demo image on an authorized Linux image-test host and retain the actual report. |
| PostgreSQL and leases | Both previously skipped cases and the forced-RLS regression passed against PostgreSQL 16.16 with a non-owner runtime role. Deployment test traverses admission, wrong image/target/signature rejection, replay and conflict, lease fencing, observer authentication, image-specific QA, signed receipt retrieval and tamper rejection. | Obtain hosted CI confirmation for the source revision used by the live rehearsal. GitHub returned no push workflow runs for the baseline SHA. |
| Live deployment and managed signing | The database integration uses synthetic execution, observer and QA inputs with distinct test signing keys. | Authorized disposable Kubernetes, approved image and test suite, actual independent observation, and managed signing command. |
| Dashboard | Production Next.js build passed. A built-server smoke in headless Edge used actual action and receipt snapshots from the PostgreSQL test. It checked the QA report digest, event history and separate receipt error state. | Browser smoke used intercepted API transport. Rehearse authenticated readback against the live control plane. |

[Package, adapter and signer JUnit](m1-qualification-local.xml) records 424
passes, no skips and exit 0. [PostgreSQL and API JUnit](m1-qualification-postgres.xml)
records 12 passes, no skips and exit 0. Schema regeneration parity passed for
34 JSON schemas. Ruff and `git diff --check` passed.

## Reproduction commands

From the repository root, with the package checkout and test dependencies available:

```powershell
rtk proxy 'C:/Users/21330/OneDrive/Documents/Workflo/.venv-m1/Scripts/python.exe' -I -c 'import sys,pathlib; root=pathlib.Path.cwd(); sys.path[:0]=[str(p) for p in [root/"apps/control-plane", root/"worker/src", root/"apps/sandbox-executor/src", *root.glob("packages/*/src")]]; import pytest; raise SystemExit(pytest.main(["packages/workflo-schema/tests","packages/sandbox-isolation/tests","worker/tests/test_deployment_adapter.py","worker/tests/test_deployment_qa.py","--import-mode=importlib","--basetemp=../.cache-m1/qualification-qa","-ra","--junitxml=docs/deployment-assurance/m1-qualification-local.xml"]))'
rtk proxy ../.venv-m1/Scripts/python.exe docs/deployment-assurance/run_qualification_postgres.py
rtk proxy npm.cmd --prefix apps/dashboard run build
rtk proxy node docs/deployment-assurance/check_qualification_dashboard.mjs
```

The [PostgreSQL harness](run_qualification_postgres.py) uses the isolated npm
package `@embedded-postgres/windows-x64@16.16.0-beta.19` installed under
`../.cache-m1/qualification-postgres`. It starts a disposable instance on loopback,
bootstraps the schema as the owner, grants a separate runtime account, and stops
the instance in a finally block. The [browser smoke](check_qualification_dashboard.mjs)
uses `playwright-core` in `../.cache-m1/qualification-browser` with installed Edge.
Use the [rehearsal runbook](M1_DEMO_RUNBOOK.md) for the live deployment gate.
