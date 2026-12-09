# Disposable deployment demonstration

The local resilience follow-up is complete: see
[M1_LOCAL_RESILIENCE.md](M1_LOCAL_RESILIENCE.md) for repeated deployments,
actual worker crashes, observer cutoff/recovery and failed-rollout evidence.
The previously unexecuted local campaign described below is historical status;
production isolation and custody gates remain separate.

The approved local repaired-candidate execution is recorded in
[M1_REPAIRED_REHEARSAL.md](M1_REPAIRED_REHEARSAL.md). Its first complete
deployment passed, including actual dashboard readback and receipt outage.
The additional repeated-run/crash/observer-outage campaign in step 6 remains
unexecuted. The original failed `ab4cbcc` run is retained separately.

Provision a dedicated Kubernetes target approved for this action, a PostgreSQL database with separate schema owner and runtime roles, a Workflo control plane over TLS and a separate signer. Run existing schema bootstrap with the schema owner, apply the runtime grants and enable RLS. Confirm the checkout and migration revision. Use `workflo_runtime` for the control plane and run the lease consumer in the same trusted service boundary. It should not be shipped with database credentials to a customer or guest environment.

Use one pre-existing Deployment, one container and an approved immutable image. Give the adapter a Kubernetes Role with only `get` and `patch` on that named Deployment and the observer a different credential with only `get` on the same resource. Kubernetes RBAC grants verbs on a resource. Add cluster admission enforcement if operators require field-level enforcement even when the adapter credential is compromised. Pin the actual resource UID in target JSON and provision the trusted API origin and CA separately.

1. Request `workflo:deployments:manage` explicitly through native OAuth device flow and approve deployment management as the project owner. Over the v2 operator API, register the agent and observer public keys at `PUT /v2/assurance/keys/{identity}/{version}`. Use different keys and the appropriate roles. Register an immutable contract at `PUT /v2/assurance/contracts/{id}/{version}`. Use the returned digest, matching target JSON and a permitted immutable image digest. For this rehearsal set `require_qa_evidence` and `require_action_approval` to false. Operator enrollment is the authorization step for this bounded contract.
2. Start the deployment lease consumer with `python -m app.services.deployment_worker --project PROJECT --worker-id WORKER --endpoint HTTPS_KUBE --target TARGET_JSON --token-file MUTATOR_TOKEN --ca-file KUBE_CA`. Install the existing worker package alongside the control plane. Run the observer separately using `python -m workflo_worker_host.deployment_observer --project PROJECT --key-version 1 --control-plane HTTPS_API --kubernetes HTTPS_KUBE --contract CONTRACT_JSON --token-file OBSERVER_TOKEN --ca-file KUBE_CA --private-key OBSERVER_KEY`.
3. Build an intent from [the generated schema](../../packages/workflo-schema/schemas/v1/deployment-intent.schema.json) with current UTC millisecond issuance, an expiry of at most five minutes, and independent random nonce and idempotency values. Submit using `python -m workflo_worker_host.deployment_submit --control-plane HTTPS_API --intent INTENT_JSON --private-key AGENT_KEY`. Retain the action ID. Repeat with identical intent inside its validity window and check that the action ID is unchanged. Preserve the original protected intent and key only at the agent boundary.
4. Open the existing dashboard at `/assurance` with a short-lived authorized token. Record the action admission, worker execution, independently observed digest and rollout generation, deterministic decision and QA state. A worker timeout does not establish the outcome. At cutoff, a missing observation remains indeterminate.
5. Export `GET /v2/assurance/actions/{action_id}/signing-evidence` with an evidence-scoped token. Provision the signer trust file independently with the project, contract digest, both enrolled public keys and applicable key revocation timestamps. Store a separately verified receipt public key. On the signer boundary invoke `python -m sandbox_isolation.deployment_receipt sign --evidence EVIDENCE --trust TRUST --public-key SIGNER_PEM --receipt RECEIPT --sign-command /approved/sign-wrapper`. The wrapper reads DSSE bytes on stdin and returns raw Ed25519 signature bytes on stdout. Only it accesses the managed key. For authorized publication, place the verified receipt as `{action_id}.json` in the API's read-only publication directory with the separately pinned trust and public-key paths configured. Reopen the console to confirm the API validates the published receipt.
6. Transfer the bundle and independently pinned public trust inputs to an offline machine. Run the same command in `verify` mode without `--sign-command`. Save exit 0. Alter a copy of the evidence and confirm exit 1. Capture a wrong-scope rejection, a worker restart after mutation and an observer outage. Repeat three complete runs against one recorded candidate. Keep any rehearsal failure in the acceptance table.

The owner subsequently authorized the retained local kind target and customer
Vault simulation. PostgreSQL, independent QA, managed signatures, offline receipt
verification and actual API/dashboard readback were executed on repaired `905b9b4`.
The disposable namespace was deleted, tokens revoked, Vault sealed and containers
stopped. The remaining operational scenarios are listed in the repaired-run record.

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

For the qualified customer sandbox, the QA-required instructions in this section
supersede the optional-QA setting in introductory step 1. The approved contract
has `require_qa_evidence=true`, `qa_producer_id=customer-qa`, and suite digest
`sha256:0a0e7c17139d95b64ed603e5aa5ffb4e6f93909a28c305c36dc8e546b59c9088`.

## Local rehearsal tooling and recovery

The customer scripts are root-supervised qualification tools for the documented
WSL sandbox, not a production customer-runner installer. They require explicit
local target/image/signer authorization and existing protected customer storage.
Never run them against a shared or production cluster. Read all paths and retained
state before execution; a recorded admitted action must not be blindly resubmitted.

- `prepare_customer_repair_run.py` checks retained Deployment UID, saves its state,
  and performs the approved seed reset using UID/resourceVersion preconditions.
- `run_customer_sandbox.py` accepts `WORKFLO_SANDBOX_SOURCE`,
  `WORKFLO_SANDBOX_CANDIDATE`, and `WORKFLO_SANDBOX_RUN`; the recorded run used
  the verified `905b9b4` source archive and run name `repair905`. It starts actual
  PostgreSQL, HTTPS API, leased worker and observer as separate service users.
- `run_customer_qa.sh` runs the approved suite using the bounded Docker broker.
  `close_customer_evidence.py` records forced RLS and exercises tamper/fencing cases.
- `resume_customer_signer.py` resumes the existing Vault key and grants a fresh
  one-hour sign-only credential. It does not generate a substitute private key.
  Keep WSL active during the workflow; idle WSL shutdown stops these containers.
- `qualify_customer_publisher.py` provisions only the dedicated publisher's narrow
  file access. `finish_customer_sandbox.py` runs the existing production receipt
  publisher as `m1-publisher`, with all capabilities dropped, control sockets and
  administrative paths masked, and only Vault egress allowed. Offline verification
  has networking disabled. The recorded additional qualification reused retained
  real evidence and wrote a separate receipt, preserving the first receipt.
- `serve_customer_receipt.py` publishes public receipt/trust inputs to the actual
  API. `check_customer_dashboard.mjs` builds the dashboard and uses headless Edge
  against that API without interception. The synthetic bearer stays in memory;
  token fields are cleared before screenshots. It restores withheld receipt files.
- `cleanup_customer_sandbox.py` deletes only the approved namespace, verifies its
  absence, revokes credentials, seals Vault, removes scoped QA sudo and stops the
  named containers. `retire_customer_signer.py` repeats signer retirement after
  the additional publisher qualification. Neither rebuilds the retained cluster.

Run the tools sequentially, wait for actual readiness/exit results, and retain
failure artifacts. Several continuation paths intentionally name `repair905`;
they are an auditable record of this supervised run, not a general repeat-run CLI.
Customer bootstrap/unseal material and runtime credentials remain under protected
`/var/lib/workflo-m1-rehearsal` storage, outside the repository and OneDrive.

This producer qualifies the image manifest and the approved suite result. It does not
infer a source commit or build lineage from container labels, and Docker on the
dedicated host does not establish Workflo Firecracker/KVM isolation.
