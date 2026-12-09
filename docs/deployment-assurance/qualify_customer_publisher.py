"""Qualify a non-root publisher against retained real deployment evidence."""

import importlib.util
import json
import os
import pwd
import subprocess
from pathlib import Path

BASE = Path("/var/lib/workflo-m1-rehearsal")
EVIDENCE = BASE / "repair905-evidence"


def prepare_boundary(output):
    try:
        account = pwd.getpwnam("m1-publisher")
    except KeyError:
        subprocess.run(
            [
                "useradd",
                "--system",
                "--user-group",
                "--no-create-home",
                "--shell",
                "/usr/sbin/nologin",
                "m1-publisher",
            ],
            check=True,
        )
        account = pwd.getpwnam("m1-publisher")
    # Grant only group traversal and the sign-only credential, never bootstrap or key storage.
    for directory in [
        BASE / "private",
        BASE / "customer-signer",
        BASE / "customer-signer/private",
        EVIDENCE,
    ]:
        os.chown(directory, 0, account.pw_gid)
        directory.chmod(0o750)
    for file, mode in [
        (BASE / "private/sign-message", 0o750),
        (BASE / "private/public.pem", 0o640),
        (BASE / "customer-signer/private/signer-token", 0o640),
    ]:
        os.chown(file, 0, account.pw_gid)
        file.chmod(mode)
    # TLS certificate is public; the Vault container retains ownership of its config.
    (BASE / "customer-signer/config").chmod(0o755)
    (BASE / "customer-signer/config/server.pem").chmod(0o644)
    for name in [
        "signing-evidence.json",
        "trust.json",
        "qa-report.json",
        "wrong-image.json",
        "tampered-report.json",
    ]:
        file = EVIDENCE / name
        if not file.exists() and name in {"wrong-image.json", "tampered-report.json"}:
            continue
        os.chown(file, 0, account.pw_gid)
        file.chmod(0o640)
    output.mkdir(mode=0o700, exist_ok=True)
    os.chown(output, account.pw_uid, account.pw_gid)


def main():
    output = EVIDENCE / "published-hardened"
    prepare_boundary(output)
    spec = importlib.util.spec_from_file_location(
        "finish", Path(__file__).with_name("finish_customer_sandbox.py")
    )
    finish = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(finish)
    action = json.loads((EVIDENCE / "receipt-results.json").read_text())["action_id"]
    receipt = output / (action + ".json")
    args = [
        "--evidence",
        str(EVIDENCE / "signing-evidence.json"),
        "--trust",
        str(EVIDENCE / "trust.json"),
        "--public-key",
        str(BASE / "private/public.pem"),
        "--receipt",
        str(receipt),
        "--qa-report",
        str(EVIDENCE / "qa-report.json"),
    ]
    signed = finish.service(
        ["sign", *args, "--sign-command", str(BASE / "private/sign-message")],
        "workflo-m1-unprivileged-publish",
        output_directory=output,
    )
    (EVIDENCE / "hardened-publisher.txt").write_bytes(signed.stdout + signed.stderr)
    assert signed.returncode == 0
    verified = finish.service(
        ["verify", *args], "workflo-m1-unprivileged-offline", True, output
    )
    assert verified.returncode == 0
    # Verify OS permissions independently of the systemd masks as an additional constraint.
    denied = []
    for target in [
        BASE / "customer-signer/private/bootstrap.json",
        BASE / "customer-signer/storage",
        BASE / "repair905-private/m1-control/session.json",
        Path("/run/docker.sock"),
    ]:
        result = subprocess.run(
            ["runuser", "-u", "m1-publisher", "--", "test", "-r", str(target)],
            capture_output=True,
            check=False,
        )
        assert result.returncode != 0
        denied.append(str(target))
    import hashlib

    (EVIDENCE / "hardened-publisher.json").write_text(
        json.dumps(
            {
                "user": "m1-publisher",
                "actual_vault_signing_exit": signed.returncode,
                "offline_verification_exit": verified.returncode,
                "receipt_sha256": hashlib.sha256(receipt.read_bytes()).hexdigest(),
                "action_id": action,
                "os_read_denied": denied,
                "network_disabled_for_verifier": True,
                "evidence_origin": "retained real repaired deployment; no new Kubernetes mutation",
            },
            indent=2,
        )
    )
    print(
        "Unprivileged publisher signed retained live evidence; offline verification and OS access denials passed."
    )


if __name__ == "__main__":
    main()
