"""Resume retained customer services and reset only the approved disposable target."""

import json
import ssl
import subprocess
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

BASE = Path("/var/lib/workflo-m1-rehearsal")


def run(*args):
    return subprocess.run(args, capture_output=True, check=True, timeout=180).stdout


def main():
    run("docker", "start", "workflo-customer-vault", "workflo-m1-local-control-plane")
    backend = BASE / "customer-signer"
    context = ssl.create_default_context(cafile=str(backend / "config/server.pem"))
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context)
    )
    bootstrap = json.loads((backend / "private/bootstrap.json").read_text())
    request = urllib.request.Request(
        "https://127.0.0.1:18200/v1/sys/unseal",
        data=json.dumps({"key": bootstrap["unseal_keys_b64"][0]}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    for attempt in range(30):
        try:
            with opener.open(request, timeout=5) as response:
                assert json.load(response)["sealed"] is False
            break
        except urllib.error.URLError:
            if attempt == 29:
                raise
            time.sleep(1)
    kubectl = [
        "docker",
        "exec",
        "workflo-m1-local-control-plane",
        "kubectl",
        "--kubeconfig=/etc/kubernetes/admin.conf",
    ]
    run(
        *kubectl,
        "wait",
        "--for=condition=Ready",
        "node/workflo-m1-local-control-plane",
        "--timeout=120s",
    )
    old = json.loads(
        run(
            *kubectl,
            "-n",
            "workflo-m1-demo",
            "get",
            "deployment",
            "workflo-m1-target",
            "-o",
            "json",
        )
    )
    seed = json.loads((BASE / "seed-deployment.json").read_text())
    assert old["metadata"]["uid"] == seed["metadata"]["uid"]
    repair_evidence = BASE / "repair905-evidence"
    repair_evidence.mkdir(mode=0o700, exist_ok=True)
    (repair_evidence / "prior-run-target.json").write_text(json.dumps(old, indent=2))
    patch = [
        {"op": "test", "path": "/metadata/uid", "value": old["metadata"]["uid"]},
        {
            "op": "test",
            "path": "/metadata/resourceVersion",
            "value": old["metadata"]["resourceVersion"],
        },
        {
            "op": "replace",
            "path": "/spec/template/spec/containers/0/image",
            "value": seed["spec"]["template"]["spec"]["containers"][0]["image"],
        },
        {
            "op": "remove",
            "path": "/metadata/annotations/workflo.dev~1deployment-action",
        },
    ]
    run(
        *kubectl,
        "-n",
        "workflo-m1-demo",
        "patch",
        "deployment",
        "workflo-m1-target",
        "--type=json",
        "-p",
        json.dumps(patch),
    )
    run(
        *kubectl,
        "-n",
        "workflo-m1-demo",
        "rollout",
        "status",
        "deployment/workflo-m1-target",
        "--timeout=120s",
    )
    archive = Path(
        "/mnt/c/Users/21330/OneDrive/Documents/Workflo/.cache-m1/m1-live-rehearsal/workflo-905b9b4.zip"
    )
    with zipfile.ZipFile(archive) as source:
        assert source.comment.decode() == "905b9b4a208ba747fbdab4560ef9f5f832ace8c1"
        source.extractall("/srv/workflo-m1-sandbox/repair-source")
    run(
        "/srv/workflo-m1-sandbox/venv/bin/pip",
        "install",
        "--no-deps",
        "/srv/workflo-m1-sandbox/repair-source/worker",
    )
    print(
        "Preserved old target evidence, reset the approved fixture, and installed repair candidate."
    )


if __name__ == "__main__":
    main()
