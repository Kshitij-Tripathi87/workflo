# Deployment Assurance Vertical Slice — Local Demo Guide

**Demo date:** 13 December 2026  
**Branch:** `demo/13-dec-2026`  
**Scope:** local, SQLite-backed API integration demonstration; not a production deployment.

## What this demo proves

The runnable demonstration is the test-backed API flow in
`apps/control-plane/tests/test_assurance_slice.py`. The test fixture creates a
FastAPI `TestClient` and an isolated temporary SQLite database for each test.
It does not require a separately running Uvicorn server.

The vertical slice demonstrates:

1. Registering a project-scoped agent identity with an Ed25519 public key.
2. Creating an action contract that binds permitted operations and target scope.
3. Signing an action request and admitting it only when identity, signature,
   contract, operation, scope and nonce checks pass.
4. Rejecting invalid signatures, nonce replay, disallowed operations,
   out-of-scope targets and revoked agents.
5. Recording fixture-supplied observations and reconciling them to
   pending/consistent/inconsistent outcomes.
6. Signing a decision receipt with a **development-only Ed25519 key**, verifying
   it, and detecting a tampered statement.

## Important limitations — disclose these during the demo

- **Execution is simulated.** This slice performs admission and reconciliation;
  it does not deploy an application, run a customer workload, or call a
  deployment adapter.
- **Observations are fixture-supplied.** The observation endpoint is exercised,
  but there is no independent customer observer/runner connected to this demo.
- **Signing is development-only.** With
  `WORKFLO_SIGNER_DEV_KEYS=1`, the private Ed25519 key is stored in the
  temporary SQLite test database. This is not Vault/HSM custody or production
  signing.
- **SQLite only.** These tests do not prove PostgreSQL migrations, RLS,
  multi-tenant production behavior or concurrency acceptance.
- **No Firecracker/KVM execution.** Production isolation Gate B remains blocked.
- **No complete dashboard workflow.** This is an API-level demonstration, not a
  polished interactive console.
- **CP001-A OAuth token hardening is separate and remains NOT_STARTED.**

Do not describe this vertical slice as production-ready, a real deployment,
independent customer observation, production signing custody, or proof of
Firecracker isolation.

## 1. Check out and inspect the demo worktree

Open PowerShell:

```powershell
Set-Location C:\Users\21330\Documents\workflo-demo

git branch --show-current
git status --short
git rev-parse HEAD
```

The branch should be `demo/13-dec-2026`. Inspect and preserve any local changes.
Do not reset, clean, stash, or overwrite work in progress just to make the demo
start.

## 2. Install the repository-local dependencies

Run from the repository root:

```powershell
python --version
python -m pip install -e .\packages\workflo-schema
python -m pip install -e .\packages\workflo-utils
python -m pip install -e .\packages\sandbox-isolation
python -m pip install -e .\apps\sandbox-executor
python -m pip install -e ".\apps\control-plane[dev]"
```

Use Python 3.11 or newer. These are the same local package dependencies used by
the repository's Control Plane CI workflow. The `[dev]` extra installs pytest
and the test dependencies.

## 3. Run the complete happy-path flow

```powershell
Set-Location .\apps\control-plane
$env:WORKFLO_SIGNER_DEV_KEYS = "1"

python -m pytest -vv -s tests/test_assurance_slice.py::test_receipt_sign_verify_and_tamper
```

This one test exercises the key narrative end-to-end inside the API test client:
agent registration, contract creation, signed action admission, recording a
fixture observation, reconciliation, receipt signing, valid verification and
tamper rejection.

Expected result: **1 passed**. Treat any different result as a failed rehearsal
and retain the failure output for diagnosis.

## 4. Run all ten vertical-slice tests

```powershell
python -m pytest -vv -s tests/test_assurance_slice.py
```

The suite covers:

| Demo behavior | Test |
|---|---|
| Valid signed action admitted | `test_full_admission_flow` |
| Wrong signing key rejected | `test_wrong_key_signature_rejected` |
| Replayed nonce rejected | `test_replay_nonce_rejected` |
| Operation outside contract rejected | `test_operation_not_in_contract_rejected` |
| Target outside contract scope rejected | `test_target_scope_outside_contract_rejected` |
| Revoked agent rejected | `test_revoked_agent_rejected` |
| No observations → pending | `test_reconcile_zero_observations_pending` |
| Matching observation → consistent | `test_reconcile_matching_observation_consistent` |
| Generation mismatch → inconsistent | `test_reconcile_generation_mismatch_inconsistent` |
| Receipt verification and tamper rejection | `test_receipt_sign_verify_and_tamper` |

The truth matrix records three consecutive local runs of this focused suite with
10 passed and 5 warnings on 10 December 2026. Re-run it in the actual demo
worktree before presenting; the recorded result is historical evidence, not a
claim that this guide has just executed the tests.

## 5. Run the broader Control Plane suite

```powershell
python -m pytest -q
```

The latest truth-matrix revision says the full suite had **not yet been rerun in
this demo worktree** because the classifier interruption interrupted that
verification; `195 passed, 1 skipped` was a baseline result from a prior
worktree. Do not quote that prior baseline as a current result. Capture the
actual pass/fail/skip totals from this command before the presentation.

A skipped PostgreSQL integration test means PostgreSQL acceptance was not run.
It is not a PostgreSQL pass.

## 6. Clean up safely

The focused tests create temporary databases through pytest's `tmp_path`
fixture and clean them up. Stop after the test process exits.

There is no need to delete `instance/control-plane.db`, run a schema drop, or
reset Git. **Do not run `git reset --hard`** as demo cleanup; it can destroy
uncommitted work and is unrelated to the test fixture lifecycle.

Clear the development signer flag in the current PowerShell session:

```powershell
Remove-Item Env:WORKFLO_SIGNER_DEV_KEYS -ErrorAction SilentlyContinue
```

## Troubleshooting

- **Missing local package/import:** rerun the five editable installs from the
  repository root and confirm the active Python interpreter is 3.11+.
- **Signer key creation fails:** confirm the test command is running the
  assurance test module, which sets the development signer flag, or set
  `WORKFLO_SIGNER_DEV_KEYS=1` only in this isolated local test session.
- **A PostgreSQL test is skipped:** record it as not run. Do not change the skip
  into a pass or point the test at production data.
- **A test fails:** keep the full traceback, current HEAD and
  `git status --short`; do not reset the worktree to hide the failure.

## Related files

- `docs/demo/DEMO_TRUTH_MATRIX.md` — implemented/simulated/blocked capability
  matrix and available evidence.
- `docs/demo/RUN_OF_SHOW.md` — presentation sequence and wording.
- `apps/control-plane/tests/test_assurance_slice.py` — executable demo proof.

**Do not use `examples/demo/run_demo.py` for this presentation.** That script
belongs to the separate Cortex Autopilot product surface; it is not the
Deployment Assurance vertical slice.
