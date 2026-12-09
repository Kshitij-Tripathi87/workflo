# M1 qualification evidence

The owner's [authoritative production qualification boundary](PRODUCTION_QUALIFICATION.md)
keeps the passed local workflow and resilience evidence accepted and tracks four
separate open production gates. Real KVM preflight has started; production Gate B
is NOT RUN because no qualifying dedicated host is available. No skipped test is
credited as production proof.

**Local resilience closure, 9 December 2026:** three repeated deployments,
crashes before and after mutation, observer recovery before/after cutoff, and
an actual failed Kubernetes rollout now have eight passing scenario checks.
Five customer-owned Vault receipts verify offline; negative scenarios issue none.
See [the preserved attempts, evidence and remaining production limits](M1_LOCAL_RESILIENCE.md).
The earlier 45 artifact hashes remain unchanged.

**Current, 9 December 2026:** the owner-approved repaired candidate
`905b9b4a208ba747fbdab4560ef9f5f832ace8c1` completed the real local Kubernetes,
QA, customer Vault signing, offline verification and live dashboard workflow.
See the [repaired rehearsal record](M1_REPAIRED_REHEARSAL.md) for evidence,
cleanup and remaining boundaries. Status is LOCAL_INTEGRATION_TESTED /
OFFLINE_VERIFIED, not production qualification or PILOT_COMPLETE.

The earlier `ab4cbcc` run failed closed on Docker 29 with no receipt; its
[failure record](M1_CUSTOMER_SANDBOX.md) remains intact. Hosted CI also passed
on descendant `ae73953`, whose application source matches repaired `905b9b4`.
The sections below preserve the earlier baseline and its then-pending gates;
they must be read with the current repaired-run record above.

## Earlier hosted CI and rehearsal baseline

The tested working tree was frozen on `qual/m1-deployment-assurance` at
`cb25f50f20c19d0ae622e48d72f95345f5fe5394`. The first
[Control Plane CI run](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/48116808325)
passed lint and schema parity, then stopped before PostgreSQL tests because
pytest collided on two top-level `tests` packages. Its
[Dashboard check](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/48116808631),
[Worker Engine check](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/48116808477),
and [CLI Agent check](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/48116808276)
passed. The follow-up commit `ab4cbcc247e043626ffeece2fe24ea501688e738`
changes only the workflow test import mode. It leaves the application source
identical to the first candidate.

The [hosted rerun](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/48117129102)
passed on that follow-up commit. It ran **17 cross-package tests** and
**202 control-plane tests**, with zero failures or skips, after bootstrapping
PostgreSQL 16 with forced RLS. Ruff passed and **34 schemas** matched. The
[job log](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/48117129102/job/147657466348)
records explicit passes for:

- `test_concurrent_admission_replay_and_project_isolation`
- `test_worker_bundle_and_independent_receipt_publication`
- `test_real_postgres_forced_rls_and_api_key_auth`

The hosted PostgreSQL and security gate is closed for the recorded candidate.

The live rehearsal remains blocked on access to the approved disposable target,
its PostgreSQL runtime, the approved OCI image and QA suite, and the managed
signing command. The workspace has no configured Kubernetes context, rehearsal
configuration or runtime database URL. The earlier loopback database and browser
smoke remain local qualification evidence. No live deployment or managed-key
signing attempt was made.

The [live rehearsal preparation record](M1_LIVE_REHEARSAL.md) lists the required
approvals, records the exact source archive hash, and provides the namespace
and QA-required contract renderer. Preparation checks ran locally without a
Kubernetes connection.

## Local qualification baseline

Recorded against the working tree based on `impl/m1-verified-evidence` at
`d0e1d39385ea86370a53c0d61f18d2ff052c57b0`.

| Gate | Verified in this workspace | Remaining qualification |
| --- | --- | --- |
| Image QA provenance | A separate producer binds signed QA to the exact OCI manifest, contract-pinned suite, report digest and action. Tests cover altered manifests, platform indexes, unrelated-image evidence and invalid receipt inputs. | Execute the approved suite against the real demo image on an authorized Linux image-test host and retain the actual report. |
| PostgreSQL and leases | Both previously skipped cases and the forced-RLS regression passed against PostgreSQL 16.16 with a non-owner runtime role. Deployment test traverses admission, wrong image/target/signature rejection, replay and conflict, lease fencing, observer authentication, image-specific QA, signed receipt retrieval and tamper rejection. | Hosted confirmation was obtained on the candidate above. The live rehearsal still requires its authorized database and target. |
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
