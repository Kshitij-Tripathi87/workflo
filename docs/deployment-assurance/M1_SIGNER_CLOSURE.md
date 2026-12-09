# Managed signer closure disposition

Date: 9 December 2026, Asia/Calcutta. Status: **BLOCKED — administrator backend approval and credential provisioning**.

## Frozen baseline

The [baseline record](evidence/signer-closure/baseline.json) records 30 artifact
hashes, source status and the changed-file list.

- Preparation commit: `a6da54d29a061123ea8e44ec05b0d70e30e5f64b`.
- Rehearsal target: `ab4cbcc247e043626ffeece2fe24ea501688e738`.
- Initial branch and head: `qual/m1-deployment-assurance` at the preparation commit.
- Merge base: the rehearsal target. The preparation commit is a descendant, not an ancestor, of the target.
- Working tree was clean and `git diff --check` passed before preparation changes.
- Image references and local artifact hashes are retained in the baseline record.
- Retained kind node ID: `d9d6588c2679ef040b721fc00099d0ce99d9c19e292f7a392ad9f2eb721dfba4`.
- Cluster/context: `workflo-m1-local` / `kind-workflo-m1-local`.
- Namespace/Deployment/container: `workflo-m1-demo` / `workflo-m1-target` / `application`.
- Host-side QA report SHA-256: `dd1b58dc4761132618c24ff95f3472e3724457a2d238c4b575aa8193a3544132`.
- Suite SHA-256: `0a0e7c17139d95b64ed603e5aa5ffb4e6f93909a28c305c36dc8e546b59c9088`.
- Seed snapshot SHA-256: `226c2e24059f8825c6f36a6c2d443f2a21db1429854cbf16e28c7303f34ee6cc`.

The read-only WSL host check found the node running despite its previous
stopped-state record. No explicit node start was issued. WSL/Docker activation
is the suspected cause. The discrepancy requires a pre-rehearsal inventory
check after managed signing qualification. The retained node was stopped again
without deleting or rebuilding it. No seed rollout or QA run was repeated.

## Backend and secure handoff

AWS KMS remains a technical candidate. No account, region, cost authorization,
managed key reference or host identity has been approved. No managed key was
created, no KMS call was made, and no signing wrapper was installed. The
root-owned private directory has mode 0700. Both `sign-message` and
`public.pem` are absent.

The administrator must return the non-secret backend/region, full key reference,
runtime principal, approved short-lived credential mechanism/configuration path,
public raw-key SHA-256 fingerprint and change reference. They must confirm the
permitted incremental cost and exact-key signing policy. Do not send private
keys, credential processes' output or session credentials through chat.

For approved AWS KMS, native Ed25519 uses `ECC_NIST_EDWARDS25519`,
`SIGN_VERIFY`, `ED25519_SHA_512` and `RAW`. The
[Sign API](https://docs.aws.amazon.com/kms/latest/APIReference/API_Sign.html)
limits input messages to 4,096 bytes. The future wrapper must reject empty or
oversized input, verify the returned key ARN and algorithm, enforce 64-byte
signature length, and pass the raw bytes unchanged. Backend selection, SDK
pinning and installed wrapper qualification follow the administrator decision.

The administrator's approved profile must include `backend`, `key_reference`,
`runtime_principal`, `credential_mechanism`, `approval_reference`,
`public_key_fingerprint`, `wrapper_sha256`, `cost_approved: true`, and
`enabled: true`. This is non-secret provisioning evidence and requires an
independent metadata/policy review. Populate it from real provisioning output,
not a sample account or invented key.

## Prepared independent challenge

[challenge_managed_signer.py](challenge_managed_signer.py) invokes only the
provisioned wrapper and independently verifies its output using the public PEM.
It creates no signing keys. It requires the exact root-only file modes and
approved wrapper/public-key hashes, performs two fresh random-nonce challenges,
and rejects altered messages and a different public trust anchor.

The administrator or independent operator runs this from the approved Linux
publisher environment after provisioning and dependency verification:

```bash
python challenge_managed_signer.py \
  --profile /var/lib/workflo-m1-rehearsal/private/signer-profile.json \
  --output /approved/evidence/signer-challenge.json
```

The verifier uses a public-only RFC 8032 test anchor for the wrong-key negative.
No test private key is generated. Its machine-readable report leaves backend
audit and least-privilege policy review pending even when signatures pass.
A local missing-prerequisite invocation returned exit 1 without producing a
challenge report. Ruff passed. Successful managed-signature challenges remain
NOT_RUN.

## Gates and evidence limitations

| Work package | Disposition |
| --- | --- |
| SA-00 source freeze | Source and artifact hashes recorded. Retained node state discrepancy recorded. |
| SA-01 approved backend | BLOCKED, administrator decision absent. |
| SA-02 key/principal | NOT_RUN. |
| SA-03 wrapper install | NOT_RUN. Challenge verifier prepared only. |
| SA-04 credential access | NOT_RUN. |
| SA-05 independent challenge | NOT_RUN against a managed key. Missing-prerequisite path rejects. |
| SA-06 restoration | NOT_RUN. Unexpected running node stopped; no rebuild. |
| SA-07 full rehearsal/fault matrix | NOT_RUN. |
| SA-08 offline receipt verification | NOT_RUN for the live candidate packet. |
| SA-09 closure | BLOCKED. |

The current runbook contains separate process commands, not one fully
instantiated full-rehearsal command. Signer and host configuration must be
resolved before that command can be frozen. The requested hardened one-shot
publisher unit also needs the exact approved credential mechanism and endpoint
to define its access and network allowlists. Do not install a permissive
placeholder unit.

The requested final receipt claims include the old image digest. The available
deployment evidence currently binds the new image, target, contract, request,
observer and QA evidence through the evidence digest. A prior-image provenance
claim must be explicitly reviewed against the immutable seed snapshot before
declaring that additional requirement met. No application source was changed
to silently expand the frozen receipt contract.
