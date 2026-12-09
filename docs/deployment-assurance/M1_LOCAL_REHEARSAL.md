# Local zero-spend rehearsal

The [managed signer closure record](M1_SIGNER_CLOSURE.md) freezes the exact
source and evidence baseline and records the outstanding administrator decision.

The local host is Ubuntu WSL2, x86_64, with 7,554 MiB total memory and about
909 GiB free disk at preflight. Docker Engine 29.1.3 and Buildx 0.30.1 were
installed through Ubuntu packages. These services remain installed and running.
kind v0.33.0 was checksum-verified and created `workflo-m1-local` with
`kindest/node:v1.35.8@sha256:07b2536e30b803ed61d1677a79df6115f798ce64c80f9e22f6ed45afd09323c0`.
Cluster creation reported Ready. No cloud resources or paid services were used.
The API uses the local kind kubeconfig. The kubeconfig is sensitive and must
remain outside the repository and evidence bundle.

The operational source is the archive of
`ab4cbcc247e043626ffeece2fe24ea501688e738` previously recorded in
[M1 live preparation](M1_LIVE_REHEARSAL.md). Preparation files and the proposed
QA suite are outside that application candidate.

## Owner-approved demo inputs

| Input | Proposed value |
| --- | --- |
| Repository | `docker.io/nginxinc/nginx-unprivileged` |
| Seed linux/amd64 manifest | `sha256:28d91bdce70ad09025ea901458fdd149259d8e05982ade79d4ef2c0d9470eb48` |
| Update linux/amd64 manifest | `sha256:209331cfcaec00da781f5b8a38e0d1c0abd00cb2b51e6ad385a30abbbdb04e15` |
| Application port | `8080` |
| Independent suite | [demo_nginx_qa.py](demo_nginx_qa.py) |
| Suite SHA-256 | `0a0e7c17139d95b64ed603e5aa5ffb4e6f93909a28c305c36dc8e546b59c9088` |
| Staged Linux executable | `/var/lib/workflo-m1-rehearsal/demo-nginx-qa` |

The raw update manifest SHA-256 matched its image digest. The two manifest
digests were resolved from the public repository's 1.27-alpine and 1.28-alpine
indexes, selecting linux/amd64. The QA suite is an independent host executable.
It checks that HTTP on container loopback port 8080 returns the nginx welcome
text and that a missing route fails. It emits a JSON report containing the
response digest. It does not claim broader software quality.

## Secure input provision

Use Ubuntu's native Linux filesystem, outside OneDrive. The root-owned directory
`/var/lib/workflo-m1-rehearsal/private` has mode 0700. The operator can use an
Ubuntu terminal with `sudo -i` to place local configuration there using their
approved credential tooling. Configuration and credentials should have mode 0600;
executables should be root-owned mode 0700. Do not paste private keys, database
passwords, bearer tokens or kubeconfig contents into chat.

The remaining owner-supplied input is the managed Ed25519 signing command and
its public PEM key, with any credential-store references needed by that command.
It must accept the exact bytes to sign on stdin and return the 64-byte raw
Ed25519 signature on stdout. Credentials stay in its approved custody boundary.
Provide only its executable path and public-key path in chat. A newly generated
ordinary local key would require a separately approved development-custody claim
and would leave managed custody unqualified.

Once approved, the local Workflo services and PostgreSQL runtime can be
provisioned for this synthetic project, with scoped agent, observer and QA
identities. No existing production access is needed. Before starting the action,
record the source hash, actual Deployment UID, canonical contract and digest,
public trust fingerprints and application endpoints.

## Qualification limits and cleanup

kind's default kindnet installation must not be assumed to enforce NetworkPolicy.
Verify enforcement or install an approved enforcement-capable CNI before crediting
network isolation. Containerized WSL execution is development evidence. Managed
signing custody requires its actual approved backend.

The owner approved the listed image digests, port and suite in this chat.
The seed Deployment successfully rolled out on the local cluster. Impersonation
checks returned yes for observer get and mutator patch on the named target,
and no for observer patch, mutator Secret reads, mutator patch of another
Deployment and mutator patch in the default namespace. These are API
authorization checks using the cluster administrator's impersonation authority.
The approved demo suite also passed against the update image in a separate
local container, which was removed afterward. The report SHA-256 is
`dd1b58dc4761132618c24ff95f3472e3724457a2d238c4b575aa8193a3544132`.
The [seed rollout](evidence/local-preflight/seed-deployment.json) and
[image smoke report](evidence/local-preflight/demo-qa-report.json) are retained.

WSL idle termination interrupted the cluster after creation. A keepalive WSL
session allowed etcd and the API to recover and the seed rollout to finish.
The cluster is stopped while managed signer provisioning is pending, preserving
the disposable node state for resumption. Restart and revalidate it before use.

The owner confirmed that no managed signer identity has been provisioned.
The proposed `private/sign-message` and `private/public.pem` files are absent.
Their custody gate requires a credential administrator to provide the approved
backend/key reference and workload authentication method, install the wrapper,
export its public key and validate an independent signing challenge.

The full action remains pending signer provisioning.
Cluster readiness and public manifest resolution do not establish completion of
the deployment action. No M1 receipt has been issued from this local environment.

After the approved rehearsal and evidence retention, remove only this cluster
with `/var/lib/workflo-m1-rehearsal/bin/kind delete cluster --name workflo-m1-local`.
Remove or revoke its scoped credentials according to the approved custody process.
Docker and Buildx installation persists until the operator elects to remove it.

Tool provenance follows the [kind release notes](https://github.com/kubernetes-sigs/kind/releases/tag/v0.33.0)
and [kind quick start](https://kind.sigs.k8s.io/docs/user/quick-start/).
