# Customer-controlled enterprise sandbox run

**Current result:** the owner-approved repair `905b9b4` subsequently completed
the live workflow, including customer Vault receipts, network-disabled offline
verification, a non-root publisher and actual dashboard/API readback. Cleanup
passed. See [the repaired run and its limits](M1_REPAIRED_REHEARSAL.md).
The original failed `ab4cbcc` attempt below is retained as historical evidence;
its pending items and retained-resource descriptions describe that first attempt.

Date: 9 December 2026. The owner approved a new local, non-dev-mode Vault
Transit service for customer-custody simulation. This supersedes the prior
restriction to an already-provisioned signer for this local simulation only.
No AWS resource or paid service was used.

## Actual live result

The frozen `ab4cbcc247e043626ffeece2fe24ea501688e738` application was extracted
into an isolated Linux runtime. Its API ran on loopback HTTPS as `m1-control`
against actual PostgreSQL with a non-owner `workflo_runtime` role and forced
RLS. Separate `m1-worker` and `m1-observer` users ran the frozen service
entry points with different narrowly scoped Kubernetes service-account tokens.
No receipt-signing credential was passed to the API, worker, observer or
workload container.

The retained Deployment UID and spec matched the recorded seed state before
execution. The API admitted action `act_3804645c807d43c8a353172ebe1c977d`.
Altered signature was rejected with HTTP 401. An unapproved image and target
were rejected with HTTP 403. An identical signed retry returned the same action.
The leased worker patched the actual Deployment to the approved update image.
The independent observer reported live state through its signed observation API.
The action remained pending with `qa_unverified`.

The actual QA producer in the frozen candidate then failed closed. Docker
29's containerd image store returned the image manifest digest as `Id`, while
the producer required the image config digest. Docker also normalized the
repository reference by removing `docker.io/`. This rejected the exact approved
manifest. No QA attestation or deployment receipt was issued.

The [observed action](evidence/customer-sandbox/observed.json),
[before snapshot](evidence/customer-sandbox/before.json),
[after snapshot](evidence/customer-sandbox/after.json), and
[summary](evidence/customer-sandbox/run-summary.json) preserve this result.
The local cluster, Vault and PostgreSQL containers are stopped with state
retained. The API, worker and observer processes were terminated. No reset of
the target to its seed image was performed.

## Customer signing boundary

Vault 1.21.4 used the pinned image
`hashicorp/vault@sha256:4e33b126a59c0c333b76fb4e894722462659a6bec7c48c9ee8cea56fccfd2569`.
It ran as the image's unprivileged vault user, with no container capabilities,
TLS, persistent file storage and audit logging. Initialization and unseal
material lives only in root-only customer host storage. The sandbox uses a
single-share software seal and `disable_mlock`; it does not qualify a
production HSM, high availability or enterprise administrator separation.

Vault generated an Ed25519 Transit key internally with export and plaintext
backup disabled. The publisher wrapper uses a one-hour, exact-key sign-only
token. The [public profile](evidence/customer-sandbox/signer-profile.json) pins
the key fingerprint, backend reference, wrapper hash and image.

The [challenge record](evidence/customer-sandbox/challenge.json) records two
fresh successful managed signatures and wrong-message/wrong-key rejection.
The [policy checks](evidence/customer-sandbox/policy-checks.json) record HTTP
403 for key export, rotation, unrelated key creation and policy changes.
Empty and 4,097-byte messages produced no signature. Two signing request IDs
were correlated to the real Vault audit log. No local receipt private key was
exported or substituted.

The customer QA user was not granted the Docker group or unrestricted Docker
socket access. A root-owned command broker permits only the approved image,
a single tracked QA container, the frozen producer's constrained create flags,
and the approved suite's loopback HTTP commands. It denies all other Docker
commands. Its scoped sudo rule remains installed for sandbox resumption and
must be removed when the sandbox is finally dismantled.

## Compatibility repair

A narrow change to `worker/src/workflo_worker_host/deployment_qa.py` accepts
either the classic config ID or the containerd manifest ID only after exact
repository and manifest binding. It uses that immutable engine ID for the
container and checks it again afterward. Only the Docker Hub prefix is
normalized. Other registries, wrong manifest digests and unrelated IDs remain
rejected. Four focused QA tests pass, including both engine modes and negative
image substitutions. Ruff passes for the changed scripts and modules.

This repair is outside the immutable `ab4cbcc` application used in the live
run. A new candidate and a complete rerun are required to qualify it. The
failed frozen-candidate record must remain intact.

## Remaining enterprise boundaries

The current frozen deployment worker consumes database leases directly. It
therefore requires the trusted database runtime boundary and is not yet an
independently enrolled, remotely distributed customer worker. Customer
deployment credentials are confined to its process, but the production
customer data-plane credential protocol remains an architecture gap.

The signer has been exercised for real local managed signatures. A hardened
publisher service, a successful image-QA-bound receipt, network-disabled offline
verification, live dashboard readback, outage/recovery scenarios and cleanup
qualification remain incomplete. The previously passed package/CI and browser
fixture tests are not credited as those missing live results.

The secret scanner found three matches, all the same non-secret signed-request
idempotency field in public API evidence. They were reviewed as false positives.
No bearer token, Vault token, private key, unseal share or database password was
copied into the evidence bundle.

Source files supporting this sandbox are provisioning and rehearsal tooling,
not replacement control-plane or orchestrator services. The Vault choice follows
the owner-approved local sandbox scope and the
[Transit API](https://developer.hashicorp.com/vault/api-docs/secret/transit).
