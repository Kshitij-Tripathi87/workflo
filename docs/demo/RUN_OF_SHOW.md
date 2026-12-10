# Deployment Assurance Vertical Slice — Run of Show

**Date:** 13 December 2026  
**Format:** narrated local terminal/API-test walkthrough  
**Duration:** approximately 6–8 minutes  
**Audience statement:** this is an early, SQLite-backed assurance vertical slice. It demonstrates admission, reconciliation and development receipt signing; it does not execute a real deployment.

## Before the session

Open these files in separate editor tabs:

- `docs/demo/DEMO_TRUTH_MATRIX.md`
- `docs/demo/DEMO_GUIDE.md`
- `apps/control-plane/app/services/action_service.py`
- `apps/control-plane/app/services/reconciliation_service.py`
- `apps/control-plane/app/services/signer_service.py`
- `apps/control-plane/tests/test_assurance_slice.py`

Use the isolated `workflo-demo` worktree and branch `demo/13-dec-2026`. Confirm the working tree state before running commands. Do not use customer data or production credentials.

## 0:00–0:45 — Frame the problem and the boundary

**Say:**

"An agent should not be trusted to perform a consequential action just because it asks. Workflo's assurance layer binds an agent identity to a permitted contract, checks each signed action against that contract, reconciles observations against the intended state, and records a verifiable decision."

"Today is an API-level vertical slice. The action lifecycle and receipt checks are implemented and tested locally. The actual deployment is simulated, observations are supplied by the test fixture, the signer is development-only, and production KVM and PostgreSQL acceptance are not being claimed."

**Show:** `DEMO_TRUTH_MATRIX.md`, especially the implemented, simulated and blocked rows.

## 0:45–2:30 — Happy path: identity → contract → admission → decision → receipt

From PowerShell, in the Control Plane directory:

```powershell
$env:WORKFLO_SIGNER_DEV_KEYS = "1"
python -m pytest -vv -s tests/test_assurance_slice.py::test_receipt_sign_verify_and_tamper
```

**Narrate the test sequence:**

1. It obtains a development demo API key and resolves the test project.
2. It creates a fresh Ed25519 agent keypair and registers the public key.
3. It creates an action contract allowing the `deploy` operation only in the declared demo scope.
4. It signs a request over the project, operation, target scope, parameter digest, nonce and timestamp.
5. The API admits the valid request. A receipt request before a decision returns HTTP 409, so undecided work is not signed.
6. The test submits a fixture observation, reconciles the intended and observed generation, and records a consistent decision.
7. The signer creates a receipt using the development-only key, and the test verifies the statement signature through the service.
8. The test changes the signed decision statement and verifies that the modified receipt is rejected.

**Say:**

"The important property is the binding: the request signature covers what the agent is asking to do, while the contract constrains what it is allowed to do. The receipt is only created after a decision exists. A changed statement no longer verifies."

**Be exact:** this is service-level signature verification in the test, not proof of a separately deployed offline verifier or production signing custody.

## 2:30–4:30 — Negative cases: show what is rejected

Run the complete focused test module:

```powershell
python -m pytest -vv -s tests/test_assurance_slice.py
```

Call out these named tests in the output:

- `test_wrong_key_signature_rejected`: a signature from an unregistered/wrong private key is rejected.
- `test_replay_nonce_rejected`: a repeated nonce is rejected.
- `test_operation_not_in_contract_rejected`: an operation outside the approved contract is rejected.
- `test_target_scope_outside_contract_rejected`: a target outside the contract scope is rejected.
- `test_revoked_agent_rejected`: revoking the agent prevents later admission.

**Say:**

"The demo is not just a successful path. It exercises the rejection paths too: identity, contract, scope, replay and revocation are enforced before an action is admitted."

Do not imply this test suite is a complete adversarial security certification.

## 4:30–5:45 — Reconciliation: pending, consistent, inconsistent

Point to the three reconciliation tests:

- `test_reconcile_zero_observations_pending`
- `test_reconcile_matching_observation_consistent`
- `test_reconcile_generation_mismatch_inconsistent`

**Say:**

"Admission does not equal success. With no observation, the result stays pending. A matching fixture observation produces a consistent verdict. A generation mismatch produces an inconsistent verdict and a failed action."

"These observations are supplied by the test fixture. We have not connected a customer-side deployment observer or runner in this slice."

## 5:45–6:45 — Close with the truth matrix

Return to `DEMO_TRUTH_MATRIX.md`.

**Say:**

"This establishes the bounded assurance flow: identity, contract, admission, observation recording, reconciliation, and a development receipt. The next engineering gates are a real execution adapter and independent observer, PostgreSQL/RLS acceptance, production signing custody, and the real Firecracker/KVM execution path."

End by separating what is demonstrated from what remains blocked.

## If the run fails

Stop the walkthrough. Preserve the complete test output, the branch HEAD and `git status --short`. Do not hide a failure by resetting the worktree or deleting databases. Rehearse again only after the exact failure is understood and the affected test passes.

## Claims not to make

- "The agent deployed the application." It did not; execution is simulated.
- "An independent production observer confirmed deployment." It did not; test observations are fixture-supplied.
- "This uses Vault/HSM." It does not; the demo signer is gated development key storage.
- "The receipt was independently verified offline." The current test verifies it through the service; a separate offline verifier is not part of this vertical slice.
- "This passed PostgreSQL/RLS or Firecracker/KVM acceptance." Those gates remain blocked/not run.
- "The dashboard is complete." The console remains incomplete; the demonstration is API-level.

## After the session

Clear the development signer environment flag:

```powershell
Remove-Item Env:WORKFLO_SIGNER_DEV_KEYS -ErrorAction SilentlyContinue
```

The focused tests use per-test temporary SQLite databases. No manual database deletion or Git reset is needed.
