# Live M1 rehearsal preparation

The operational candidate is `ab4cbcc247e043626ffeece2fe24ea501688e738`, qualified
by [Control Plane CI](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/48117129102).
The preparation helpers are kept outside the candidate application source. Do
not start application services from a later working tree.

## Required access and approvals

| Owner input | Required before |
| --- | --- |
| Approval to create `workflo-m1-demo` on an explicitly disposable Kubernetes cluster, approved context or kubeconfig path, API CA and destination | Server-side validation and environment creation. Setup identity needs namespace creation and permission to create the namespaced Deployment, ServiceAccounts, Roles, RoleBindings and NetworkPolicy. TokenRequest should be permitted for the two named ServiceAccounts, or issued by the cluster operator. |
| Approved seed and update OCI manifest references, both `registry/repository@sha256:…`, in the same repository, and a confirmed non-root application listen port | Rendering the namespace manifest and immutable QA-required contract. Both images must work without network egress or mounted credentials. Supply an approved registry pull mechanism when required. |
| Approved Linux QA host with Docker Engine and Buildx and independently approved executable suite and SHA-256 | Running image-bound QA against the exact update manifest. Supply a protected QA producer key and registry access through approved channels. |
| Authorized Workflo TLS endpoint, project owner OAuth approval and rehearsal PostgreSQL | Bootstrapping with separate schema-owner and runtime roles, provisioning scoped application identities and starting the API and lease worker from the recorded source. |
| Protected Ed25519 agent, observer and QA identities, managed Ed25519 signing command and pinned public key, publication path and trust configuration | Issuing and verifying an independent receipt. Supply non-secret paths and references in chat, with secrets and private keys handled through approved credential storage. |

If existing disposable capacity is unavailable, identify the approved host or
cloud account and budget before any new infrastructure is provisioned. A
namespace on a production or unapproved shared cluster is outside this rehearsal.

## Prepare and validate the target

The [renderer](prepare_rehearsal.py) performs no network requests and never
changes Kubernetes state. It generates a namespace, one Deployment, a deny
NetworkPolicy for the target pods, and separate service accounts and roles.
The workload runs without an automounted service account token. The worker can
get and patch only the named Deployment; the observer can only get it.
Kubernetes RBAC scopes access to a resource, so field-level enforcement requires
a separate reviewed cluster admission policy if the approved environment
requires it. NetworkPolicy enforcement depends on the cluster network plugin.
See the [Kubernetes RBAC reference](https://kubernetes.io/docs/reference/access-authn-authz/rbac/#referring-to-resources)
and [service account configuration](https://kubernetes.io/docs/tasks/configure-pod-container/configure-service-account/).

Run on the approved setup host using Bash, with `CONTEXT`, `SEED_IMAGE`,
`UPDATE_IMAGE`, and `APP_PORT` supplied by the operator:

```bash
set -euo pipefail
: "${CONTEXT:?}" "${SEED_IMAGE:?}" "${UPDATE_IMAGE:?}" "${APP_PORT:?}"
python docs/deployment-assurance/prepare_rehearsal.py manifest \
  --seed "$SEED_IMAGE" --candidate-image "$UPDATE_IMAGE" --port "$APP_PORT" > rehearsal-k8s.json
existing="$(kubectl --context "$CONTEXT" get ns workflo-m1-demo --ignore-not-found -o name)"
test -z "$existing"
kubectl --context "$CONTEXT" create --dry-run=server \
  -f <(python -c 'import json; print(json.dumps(json.load(open("rehearsal-k8s.json"))["items"][0]))')
kubectl --context "$CONTEXT" create \
  -f <(python -c 'import json; print(json.dumps(json.load(open("rehearsal-k8s.json"))["items"][0]))')
python -c 'import json; x=json.load(open("rehearsal-k8s.json")); x["items"]=x["items"][1:]; print(json.dumps(x))' > namespaced.json
kubectl --context "$CONTEXT" create --dry-run=server -f namespaced.json
kubectl --context "$CONTEXT" create -f namespaced.json
kubectl --context "$CONTEXT" -n workflo-m1-demo rollout status deployment/workflo-m1-target --timeout=120s
kubectl --context "$CONTEXT" -n workflo-m1-demo get deployment workflo-m1-target -o json > seed-deployment.json
```

Before mutation, use the worker's and observer's actual approved credentials
to verify named Deployment access and to confirm that the observer cannot patch,
neither can get Secrets or patch other Deployments, and neither may access target
resources in other namespaces. Issue time-limited worker and observer tokens
separately and keep token files outside the evidence directory. For example,
from the setup identity on the approved host:

```bash
umask 077
kubectl --context "$CONTEXT" -n workflo-m1-demo create token m1-mutator --duration=30m > "$MUTATOR_TOKEN_FILE"
kubectl --context "$CONTEXT" -n workflo-m1-demo create token m1-observer --duration=30m > "$OBSERVER_TOKEN_FILE"
```

Generate the contract from the actual seed rollout. Use a fresh contract ID for
the new Deployment UID. Preserve the returned server-side contract digest.
The renderer rejects a rollout from another namespace, a seed image mismatch,
a stale generation, and a candidate image equal to the seed.

```bash
python docs/deployment-assurance/prepare_rehearsal.py contract \
  --seed "$SEED_IMAGE" --candidate-image "$UPDATE_IMAGE" --deployment seed-deployment.json \
  --cluster "$WORKFLO_CLUSTER_ID" --contract-id "$CONTRACT_ID" --observer-id "$OBSERVER_ID" \
  --qa-producer "$QA_PRODUCER_ID" --qa-suite-digest "$QA_SUITE_DIGEST" > contract.json
python -c 'import json; print(json.dumps(json.load(open("contract.json"))["target"], indent=2))' > target.json
```

Follow the [workflow runbook](M1_DEMO_RUNBOOK.md) with `require_qa_evidence`
enabled. Run the first authenticated mutation only after all access checks pass.
For each run capture the candidate SHA, cluster context fingerprint, namespace
and Deployment UID, admitted action ID, duplicate-request result, negative
admission and stale-lease results, seed and update manifests, Kubernetes rollout
evidence, signed observer event, signed QA packet and report, signed receipt,
offline verify and tamper exit codes, and live console readback. Use synthetic
rehearsal data. Do not put credentials or private keys in the evidence directory.
After approved evidence retention, the cluster operator removes only the
rehearsal namespace and issues any required credential revocations.

## Current execution evidence

The source archive and renderer are local preparation artifacts. The archive's
embedded Git revision and ZIP integrity checked out. Its SHA-256 is
`605afa387265a7ea41708c8a15b547ae5fde63de66cfc8ca50f277a7b6015c89`.
Fixture checks verified named RBAC, namespace scoping and validation against the
candidate's QA-required contract model. Tagged images, the same seed and update
digest, a wrong namespace, a wrong seed and a stale rollout were rejected.
Kubernetes
server-side dry-run, namespace creation, workload mutation, live QA, managed
signing and live browser readback are pending approved infrastructure and
inputs. No cloud resources have been created and no deployment has been attempted.
