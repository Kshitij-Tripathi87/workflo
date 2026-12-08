"""Render the M1 disposable target or derive a contract from its initial rollout."""
import argparse
import json
import re
from pathlib import Path

CANDIDATE = "ab4cbcc247e043626ffeece2fe24ea501688e738"
NAMESPACE = "workflo-m1-demo"
DEPLOYMENT = "workflo-m1-target"
CONTAINER = "application"
LABELS = {"app.kubernetes.io/name": DEPLOYMENT}
IMAGE_RE = re.compile(r"[a-z0-9.-]+(?::[0-9]{1,5})?(?:/[a-z0-9][a-z0-9._-]*)+@sha256:[a-f0-9]{64}")
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
DIGEST = re.compile(r"sha256:[a-f0-9]{64}")


def checked(value, pattern):
    if not pattern.fullmatch(value):
        raise argparse.ArgumentTypeError("invalid rehearsal identifier or digest")
    return value


def resource(api, kind, name, *, namespaced=True, **fields):
    metadata = {"name": name}
    if namespaced:
        metadata["namespace"] = NAMESPACE
    return {"apiVersion": api, "kind": kind, "metadata": metadata, **fields}


def image_update(seed, candidate):
    seed_repository, _ = seed.split("@", 1)
    repository, digest = candidate.split("@", 1)
    if seed_repository != repository or seed == candidate:
        raise ValueError("the candidate must be a distinct immutable image in the approved seed repository")
    return repository, digest


def render(seed, port):
    namespace = resource("v1", "Namespace", NAMESPACE, namespaced=False)
    namespace["metadata"]["labels"] = {
        "pod-security.kubernetes.io/enforce": "restricted",
        "workflo.dev/purpose": "m1-rehearsal",
    }
    namespace["metadata"]["annotations"] = {"workflo.dev/source-sha": CANDIDATE}
    target = resource("apps/v1", "Deployment", DEPLOYMENT, spec={
        "replicas": 1,
        "selector": {"matchLabels": LABELS},
        "template": {
            "metadata": {"labels": LABELS},
            "spec": {
                "automountServiceAccountToken": False,
                "securityContext": {"runAsNonRoot": True, "seccompProfile": {"type": "RuntimeDefault"}},
                "containers": [{
                    "name": CONTAINER, "image": seed,
                    "readinessProbe": {"tcpSocket": {"port": port}, "periodSeconds": 3, "timeoutSeconds": 2},
                    "securityContext": {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}},
                    "resources": {
                        "requests": {"cpu": "50m", "memory": "32Mi"},
                        "limits": {"cpu": "500m", "memory": "256Mi"},
                    },
                }],
            },
        },
    })
    items = [namespace, target, resource("networking.k8s.io/v1", "NetworkPolicy", "isolate-target", spec={
        "podSelector": {"matchLabels": LABELS},
        "policyTypes": ["Ingress", "Egress"],
        "ingress": [],
        "egress": [],
    })]
    api = "rbac.authorization.k8s.io"
    for name, verbs in (("m1-mutator", ["get", "patch"]), ("m1-observer", ["get"])):
        items.extend([
            resource("v1", "ServiceAccount", name, automountServiceAccountToken=False),
            resource(api + "/v1", "Role", name, rules=[{
                "apiGroups": ["apps"], "resources": ["deployments"], "resourceNames": [DEPLOYMENT], "verbs": verbs,
            }]),
            resource(api + "/v1", "RoleBinding", name,
                     roleRef={"apiGroup": api, "kind": "Role", "name": name},
                     subjects=[{"kind": "ServiceAccount", "name": name, "namespace": NAMESPACE}]),
        ])
    return {"apiVersion": "v1", "kind": "List", "items": items}


def contract(args):
    deployment = json.loads(args.deployment.read_text(encoding="utf-8"))
    meta, spec, status = deployment["metadata"], deployment["spec"], deployment["status"]
    if (deployment.get("kind"), meta.get("namespace"), meta.get("name")) != ("Deployment", NAMESPACE, DEPLOYMENT):
        raise ValueError("unexpected Deployment identity")
    containers = spec["template"]["spec"]["containers"]
    if len(containers) != 1 or containers[0]["name"] != CONTAINER or containers[0]["image"] != args.seed:
        raise ValueError("the live Deployment does not contain the approved seed image")
    if (spec.get("replicas") != 1 or status.get("observedGeneration") != meta.get("generation")
            or any(status.get(key) != 1 for key in ("replicas", "updatedReplicas", "readyReplicas", "availableReplicas"))):
        raise ValueError("the initial Deployment has not rolled out")
    repository, digest = image_update(args.seed, args.candidate_image)
    return {
        "schema_version": "1",
        "contract_id": args.contract_id,
        "version": 1,
        "target": {"cluster": args.cluster, "namespace": NAMESPACE, "deployment": DEPLOYMENT,
                   "container": CONTAINER, "uid": checked(meta["uid"], IDENTIFIER)},
        "image_repository": repository,
        "allowed_digests": [digest],
        "observer_id": args.observer_id,
        "observation_seconds": 900,
        "require_qa_evidence": True,
        "require_action_approval": False,
        "qa_producer_id": args.qa_producer,
        "qa_suite_digest": args.qa_suite_digest,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    manifest = modes.add_parser("manifest")
    manifest.add_argument("--seed", type=lambda v: checked(v, IMAGE_RE), required=True)
    manifest.add_argument("--candidate-image", type=lambda v: checked(v, IMAGE_RE), required=True)
    manifest.add_argument("--port", type=int, choices=range(1024, 65536), metavar="1024..65535", required=True)
    policy = modes.add_parser("contract")
    policy.add_argument("--seed", type=lambda v: checked(v, IMAGE_RE), required=True)
    policy.add_argument("--candidate-image", type=lambda v: checked(v, IMAGE_RE), required=True)
    policy.add_argument("--deployment", type=Path, required=True)
    for name in ("cluster", "contract-id", "observer-id", "qa-producer"):
        policy.add_argument(f"--{name}", type=lambda v: checked(v, IDENTIFIER), required=True)
    policy.add_argument("--qa-suite-digest", type=lambda v: checked(v, DIGEST), required=True)
    args = parser.parse_args()
    try:
        if args.mode == "manifest":
            image_update(args.seed, args.candidate_image)
            result = render(args.seed, args.port)
        else:
            result = contract(args)
    except (OSError, ValueError, KeyError, TypeError, argparse.ArgumentTypeError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
