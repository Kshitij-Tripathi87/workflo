"""Retire the final publisher credential and retain its public qualification evidence."""

import json
import ssl
import subprocess
import urllib.request
from pathlib import Path

BASE = Path("/var/lib/workflo-m1-rehearsal")
SIGNER = BASE / "customer-signer"
EVIDENCE = BASE / "repair905-evidence"
OUTPUT = Path(
    "/mnt/c/Users/21330/OneDrive/Documents/Workflo/org-workflo/docs/deployment-assurance/evidence/customer-repair905"
)


def main():
    subprocess.run(
        ["python3", str(Path(__file__).with_name("check_customer_vault_policy.py"))],
        check=True,
        capture_output=True,
    )
    identity = json.loads((SIGNER / "evidence/repair905-identity.json").read_text())
    bootstrap = json.loads((SIGNER / "private/bootstrap.json").read_text())
    token = (SIGNER / "private/signer-token").read_text().strip()
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(
            context=ssl.create_default_context(cafile=str(SIGNER / "config/server.pem"))
        ),
    )
    for endpoint, body in [
        ("auth/token/revoke-accessor", {"accessor": identity["accessor"]}),
        ("sys/seal", {}),
    ]:
        request = urllib.request.Request(
            "https://127.0.0.1:18200/v1/" + endpoint,
            data=json.dumps(body).encode(),
            headers={
                "X-Vault-Token": bootstrap["root_token"],
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with opener.open(request, timeout=10) as response:
            assert response.status == 204
    subprocess.run(
        ["docker", "stop", "workflo-customer-vault"],
        check=True,
        capture_output=True,
        timeout=60,
    )
    stopped = json.loads(
        subprocess.run(
            ["docker", "inspect", "workflo-customer-vault"],
            check=True,
            capture_output=True,
        ).stdout
    )[0]
    assert not stopped["State"]["Running"]
    (SIGNER / "private/signer-token").unlink()
    for name in ["hardened-publisher.json", "hardened-publisher.txt"]:
        (OUTPUT / name).write_bytes((EVIDENCE / name).read_bytes())
    action = json.loads((EVIDENCE / "hardened-publisher.json").read_text())["action_id"]
    (OUTPUT / "receipt-hardened.json").write_bytes(
        (EVIDENCE / "published-hardened" / (action + ".json")).read_bytes()
    )
    (OUTPUT / "signer-policy-checks-final.json").write_bytes(
        (SIGNER / "evidence/policy-checks.json").read_bytes()
    )
    (OUTPUT / "signer-identity-hardened.json").write_text(
        json.dumps(identity, indent=2)
    )
    (OUTPUT / "publisher-retirement.json").write_text(
        json.dumps(
            {
                "sign_only_token_revoked": True,
                "token_file_removed": True,
                "vault_sealed": True,
                "vault_running": False,
                "key_storage_retained": "sealed customer-local software storage",
            },
            indent=2,
        )
    )
    for file in OUTPUT.iterdir():
        if file.is_file():
            assert token.encode() not in file.read_bytes()
    print(
        "Final non-root publisher credential revoked; Vault sealed and stopped; public proof retained."
    )


if __name__ == "__main__":
    main()
