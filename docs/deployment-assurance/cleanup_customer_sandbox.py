"""Retire authorized disposable resources and export only reviewed public evidence."""

import hashlib
import json
import os
import signal
import ssl
import subprocess
import time
import urllib.request
from pathlib import Path

BASE = Path("/var/lib/workflo-m1-rehearsal")
EVIDENCE = BASE / "repair905-evidence"
PRIVATE = BASE / "repair905-private"
SIGNER = BASE / "customer-signer"
REPO = Path("/mnt/c/Users/21330/OneDrive/Documents/Workflo/org-workflo")


def run(*args, check=True):
    return subprocess.run(args, capture_output=True, check=check, timeout=120)


def main():
    os.umask(0o077)
    identity = json.loads((SIGNER / "evidence/repair905-identity.json").read_text())
    profile = json.loads((SIGNER / "evidence/signer-profile.json").read_text())
    profile["runtime_principal"] = identity["accessor"]
    (EVIDENCE / "signer-profile.json").write_text(json.dumps(profile, indent=2))
    run(
        "python3",
        str(REPO / "docs/deployment-assurance/challenge_managed_signer.py"),
        "--profile",
        str(EVIDENCE / "signer-profile.json"),
        "--output",
        str(EVIDENCE / "signer-challenges.json"),
    )
    run(
        "python3",
        str(REPO / "docs/deployment-assurance/check_customer_vault_policy.py"),
    )
    (EVIDENCE / "signer-policy-checks.json").write_bytes(
        (SIGNER / "evidence/policy-checks.json").read_bytes()
    )
    (EVIDENCE / "signer-identity.json").write_bytes(
        (SIGNER / "evidence/repair905-identity.json").read_bytes()
    )
    (EVIDENCE / "receipt-public.pem").write_bytes(
        (BASE / "private/public.pem").read_bytes()
    )
    (EVIDENCE / "qa-packet.json").write_bytes(
        (PRIVATE / "m1-qa/packet.json").read_bytes()
    )
    kube = [
        "docker",
        "exec",
        "workflo-m1-local-control-plane",
        "kubectl",
        "--kubeconfig=/etc/kubernetes/admin.conf",
    ]
    (EVIDENCE / "after.json").write_bytes(
        run(
            *kube,
            "-n",
            "workflo-m1-demo",
            "get",
            "deployment",
            "workflo-m1-target",
            "-o",
            "json",
        ).stdout
    )
    rbac = []
    for sa, verb, resource, permitted in [
        ("m1-mutator", "patch", "deployment/workflo-m1-target", True),
        ("m1-observer", "get", "deployment/workflo-m1-target", True),
        ("m1-observer", "patch", "deployment/workflo-m1-target", False),
        ("m1-mutator", "get", "secrets", False),
        ("m1-mutator", "patch", "deployment/unrelated", False),
    ]:
        result = run(
            *kube,
            "auth",
            "can-i",
            verb,
            resource,
            "-n",
            "workflo-m1-demo",
            "--as=system:serviceaccount:workflo-m1-demo:" + sa,
            check=False,
        )
        actual = result.stdout.strip() == b"yes"
        assert actual == permitted
        rbac.append(
            {"identity": sa, "verb": verb, "resource": resource, "allowed": actual}
        )
    (EVIDENCE / "rbac-checks.json").write_text(json.dumps(rbac, indent=2))
    # Stop only the dedicated rehearsal service identities, without printing their environment.
    processes = []
    import pwd

    uids = {
        pwd.getpwnam(name).pw_uid
        for name in ["m1-control", "m1-worker", "m1-observer", "m1-qa"]
    }
    for entry in Path("/proc").iterdir():
        try:
            if entry.name.isdigit() and entry.stat().st_uid in uids:
                processes.append(int(entry.name))
                os.kill(int(entry.name), signal.SIGTERM)
        except (ProcessLookupError, FileNotFoundError):
            pass
    time.sleep(2)
    assert not any(Path("/proc", str(pid)).exists() for pid in processes)
    deleted = run(
        *kube, "delete", "namespace", "workflo-m1-demo", "--wait=true", "--timeout=90s"
    )
    absent = run(*kube, "get", "namespace", "workflo-m1-demo", check=False)
    assert absent.returncode != 0 and b"NotFound" in absent.stderr
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(
            context=ssl.create_default_context(cafile=str(SIGNER / "config/server.pem"))
        ),
    )
    bootstrap = json.loads((SIGNER / "private/bootstrap.json").read_text())

    def admin(path, body):
        req = urllib.request.Request(
            "https://127.0.0.1:18200/v1/" + path,
            data=json.dumps(body).encode(),
            headers={
                "Content-Type": "application/json",
                "X-Vault-Token": bootstrap["root_token"],
            },
            method="POST",
        )
        with opener.open(req, timeout=10) as response:
            return response.status

    assert (
        admin("auth/token/revoke-accessor", {"accessor": identity["accessor"]}) == 204
    )
    rejected = subprocess.run(
        [str(BASE / "private/sign-message")],
        input=b"credential-retirement-check",
        capture_output=True,
        timeout=15,
        check=False,
    )
    assert rejected.returncode != 0 and not rejected.stdout
    assert admin("sys/seal", {}) == 204
    containers = [
        "workflo-postgres-repair905",
        "workflo-enterprise-postgres",
        "workflo-customer-vault",
        "workflo-m1-local-control-plane",
    ]
    run("docker", "stop", *containers)
    state = {
        name: json.loads(run("docker", "inspect", name).stdout)[0]["State"]["Running"]
        for name in containers
    }
    assert not any(state.values())
    sudoers = Path("/etc/sudoers.d/workflo-m1-qa")
    sudoers.unlink(missing_ok=True)
    assert not sudoers.exists()
    for name in ["m1-worker", "m1-observer"]:
        (PRIVATE / name / "kube-token").unlink(missing_ok=True)
    (SIGNER / "private/signer-token").unlink()
    cleanup = {
        "namespace": "workflo-m1-demo",
        "namespace_absent": True,
        "deletion": deleted.stdout.decode().strip(),
        "dedicated_processes_stopped": True,
        "containers_running": state,
        "vault_sign_only_token_revoked": True,
        "revoked_credential_cannot_sign": True,
        "vault_sealed": True,
        "qa_sudo_rule_removed": True,
        "retention": "Cluster, stopped databases, and sealed customer Vault storage retained; no cluster rebuild.",
        "network_policy_enforcement": "Not established by kindnet; no isolation claim.",
    }
    (EVIDENCE / "cleanup.json").write_text(json.dumps(cleanup, indent=2))
    archive = Path(
        "/mnt/c/Users/21330/OneDrive/Documents/Workflo/.cache-m1/m1-live-rehearsal/workflo-905b9b4.zip"
    )
    (EVIDENCE / "source.json").write_text(
        json.dumps(
            {
                "commit": "905b9b4a208ba747fbdab4560ef9f5f832ace8c1",
                "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
                "approved_rerun": True,
            },
            indent=2,
        )
    )
    out = REPO / "docs/deployment-assurance/evidence/customer-repair905"
    out.mkdir(exist_ok=True)
    names = [
        "source.json",
        "admitted.json",
        "before.json",
        "after.json",
        "contract.json",
        "intent.json",
        "observed.json",
        "public-enrollments.json",
        "run-summary.json",
        "live-action.json",
        "signing-evidence.json",
        "trust.json",
        "qa-report.json",
        "qa-packet.json",
        "receipt-public.pem",
        "receipt-results.json",
        "offline-verify.txt",
        "publisher.txt",
        "database-facts.json",
        "negative-checks.json",
        "api-final-action.json",
        "api-final-receipt.json",
        "postgres-lease.xml",
        "postgres-lease.txt",
        "signer-profile.json",
        "signer-challenges.json",
        "signer-policy-checks.json",
        "signer-identity.json",
        "rbac-checks.json",
        "cleanup.json",
    ]
    # Exact-value scan before exporting against the actual local credential corpus.
    secrets = [bootstrap["root_token"], *bootstrap["unseal_keys_b64"]]
    session = json.loads((PRIVATE / "m1-control/session.json").read_text())
    secrets.append(session["headers"]["Authorization"].split(" ", 1)[1])
    runtime = json.loads((PRIVATE / "api-runtime.json").read_text())["env"]
    from urllib.parse import urlparse

    secrets.extend(
        [urlparse(runtime["DATABASE_URL"]).password, runtime["MASTER_KEK_HEX"]]
    )
    for name in names:
        data = (EVIDENCE / name).read_bytes()
        assert b"PRIVATE KEY-----" not in data
        assert not any(value and value.encode() in data for value in secrets)
        (out / name).write_bytes(data)
    manifest = {
        file.name: hashlib.sha256(file.read_bytes()).hexdigest()
        for file in sorted(out.iterdir())
        if file.is_file() and file.name != "SHA256SUMS.json"
    }
    (out / "SHA256SUMS.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(
        "Cleanup verified; exported",
        len(manifest),
        "public artifacts with hashes and exact-value credential checks.",
    )


if __name__ == "__main__":
    main()
