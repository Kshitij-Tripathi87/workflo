# Disposable deployment demonstration

Provision a dedicated Kubernetes target approved for this action, a PostgreSQL database with separate schema owner and runtime roles, a Workflo control plane over TLS and a separate signer. Run existing schema bootstrap with the schema owner, apply the runtime grants and enable RLS. Confirm the checkout and migration revision. Use `workflo_runtime` for the control plane and run the lease consumer in the same trusted service boundary. It should not be shipped with database credentials to a customer or guest environment.

Use one pre-existing Deployment, one container and an approved immutable image. Give the adapter a Kubernetes Role with only `get` and `patch` on that named Deployment and the observer a different credential with only `get` on the same resource. Kubernetes RBAC grants verbs on a resource. Add cluster admission enforcement if operators require field-level enforcement even when the adapter credential is compromised. Pin the actual resource UID in target JSON and provision the trusted API origin and CA separately.

1. Request `workflo:deployments:manage` explicitly through native OAuth device flow and approve deployment management as the project owner. Over the v2 operator API, register the agent and observer public keys at `PUT /v2/assurance/keys/{identity}/{version}`. Use different keys and the appropriate roles. Register an immutable contract at `PUT /v2/assurance/contracts/{id}/{version}`. Use the returned digest, matching target JSON and a permitted immutable image digest. For this rehearsal set `require_qa_evidence` and `require_action_approval` to false. Operator enrollment is the authorization step for this bounded contract.
2. Start the deployment lease consumer with `python -m app.services.deployment_worker --project PROJECT --worker-id WORKER --endpoint HTTPS_KUBE --target TARGET_JSON --token-file MUTATOR_TOKEN --ca-file KUBE_CA`. Install the existing worker package alongside the control plane. Run the observer separately using `python -m workflo_worker_host.deployment_observer --project PROJECT --key-version 1 --control-plane HTTPS_API --kubernetes HTTPS_KUBE --contract CONTRACT_JSON --token-file OBSERVER_TOKEN --ca-file KUBE_CA --private-key OBSERVER_KEY`.
3. Build an intent from [the generated schema](../../packages/workflo-schema/schemas/v1/deployment-intent.schema.json) with current UTC millisecond issuance, an expiry of at most five minutes, and independent random nonce and idempotency values. Submit using `python -m workflo_worker_host.deployment_submit --control-plane HTTPS_API --intent INTENT_JSON --private-key AGENT_KEY`. Retain the action ID. Repeat with identical intent inside its validity window and check that the action ID is unchanged. Preserve the original protected intent and key only at the agent boundary.
4. Open the existing dashboard at `/assurance` with a short-lived authorized token. Record the action admission, worker execution, independently observed digest and rollout generation, deterministic decision and QA state. A worker timeout does not establish the outcome. At cutoff, a missing observation remains indeterminate.
5. Export `GET /v2/assurance/actions/{action_id}/signing-evidence` with an evidence-scoped token. Provision the signer trust file independently with the project, contract digest, both enrolled public keys and applicable key revocation timestamps. Store a separately verified receipt public key. On the signer boundary invoke `python -m sandbox_isolation.deployment_receipt sign --evidence EVIDENCE --trust TRUST --public-key SIGNER_PEM --receipt RECEIPT --sign-command /approved/sign-wrapper`. The wrapper reads DSSE bytes on stdin and returns raw Ed25519 signature bytes on stdout. Only it accesses the managed key. For authorized publication, place the verified receipt as `{action_id}.json` in the API's read-only publication directory with the separately pinned trust and public-key paths configured. Reopen the console to confirm the API validates the published receipt.
6. Transfer the bundle and independently pinned public trust inputs to an offline machine. Run the same command in `verify` mode without `--sign-command`. Save exit 0. Alter a copy of the evidence and confirm exit 1. Capture a wrong-scope rejection, a worker restart after mutation and an observer outage. Repeat three complete runs against one recorded candidate. Keep any rehearsal failure in the acceptance table.

A disposable Kubernetes target, approved Kubernetes credentials, the PostgreSQL runtime and managed signing command have not been supplied in this workspace. The runbook has not been executed against a live environment.

## Qualification with required image QA

Enroll a fourth key with the `qa_producer` role. Pin its identity and the SHA-256 of
the independent executable suite in `qa_producer_id` and `qa_suite_digest`, and set
`require_qa_evidence` to true in the approved contract. Use an OCI single-platform
manifest digest for the approved demo image. The suite receives one Docker container
ID and must exit zero with a nonempty report only when its independent checks pass.
Provision the suite as a reviewed, self-contained executable on the trusted test host.

After admission, run the producer before the observation deadline on a dedicated Linux
image-test host with Docker Engine and Buildx. The producer verifies registry manifest
bytes, checks the pulled engine image config against the manifest, then runs the
approved suite against the container created from that exact local image ID. It drops
container capabilities and networking, supplies no host volume or deployment key,
and only loads the independent attestation key after the container is removed.

```bash
python -m workflo_worker_host.deployment_qa \
  --contract CONTRACT_JSON --intent INTENT_JSON --action-id ACTION_ID \
  --suite APPROVED_SUITE --key QA_PRIVATE_KEY --key-version 1 \
  --report QA_REPORT --packet QA_PACKET --control-plane HTTPS_API
```

Provision the independent QA enrollment as `qa_producer` in the signer trust file.
Include `--qa-report QA_REPORT` during signing and offline verification when
qualifying the report bytes. The receipt verifies the signed evidence and its report
digest. A verified image test alone cannot satisfy the deployment observation.
Record the exact manifest digest, suite digest, signed packet, report digest,
live deployment observation and offline tamper failure together.

This producer qualifies the image manifest and the approved suite result. It does not
infer a source commit or build lineage from container labels, and Docker on the
dedicated host does not establish Workflo Firecracker/KVM isolation.
