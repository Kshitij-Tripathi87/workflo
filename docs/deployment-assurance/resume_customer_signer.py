"""Resume retained Vault and grant a fresh bounded sign-only sandbox credential."""

import base64
import hashlib
import json
import os
import ssl
import subprocess
import time
import urllib.request
from pathlib import Path


def main():
    os.umask(0o077)
    base = Path("/var/lib/workflo-m1-rehearsal/customer-signer")
    subprocess.run(
        ["docker", "start", "workflo-customer-vault"], check=True, capture_output=True
    )
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(
            context=ssl.create_default_context(cafile=str(base / "config/server.pem"))
        ),
    )
    bootstrap = json.loads((base / "private/bootstrap.json").read_text())

    def call(path, body=None, admin=False):
        request = urllib.request.Request(
            "https://127.0.0.1:18200/v1/" + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers={
                "Content-Type": "application/json",
                **({"X-Vault-Token": bootstrap["root_token"]} if admin else {}),
            },
        )
        with opener.open(request, timeout=10) as response:
            return json.load(response)

    for attempt in range(30):
        try:
            assert (
                call("sys/unseal", {"key": bootstrap["unseal_keys_b64"][0]})["sealed"]
                is False
            )
            break
        except OSError:
            if attempt == 29:
                raise
            time.sleep(1)
    metadata = call("transit/keys/m1-receipt", admin=True)["data"]
    fingerprint = hashlib.sha256(
        base64.b64decode(metadata["keys"]["1"]["public_key"])
    ).hexdigest()
    assert (
        fingerprint
        == "c8b866fb30a032ae1a6164d26d2becd629fd35217a6102c695d304e383e2fcc1"
    )
    assert (
        metadata["type"] == "ed25519"
        and not metadata["exportable"]
        and not metadata["allow_plaintext_backup"]
    )
    identity = call(
        "auth/token/create",
        {
            "policies": ["m1-sign-only"],
            "no_default_policy": True,
            "ttl": "1h",
            "explicit_max_ttl": "1h",
        },
        admin=True,
    )["auth"]
    token = base / "private/signer-token"
    token.write_text(identity["client_token"])
    token.chmod(0o600)
    record = {
        "key_fingerprint": fingerprint,
        "key_unchanged": True,
        "policies": identity["policies"],
        "lease_duration": identity["lease_duration"],
        "accessor": identity["accessor"],
        "exportable": metadata["exportable"],
    }
    (base / "evidence/repair905-identity.json").write_text(json.dumps(record, indent=2))
    print(
        "Retained customer key verified; fresh one-hour sign-only identity provisioned."
    )


if __name__ == "__main__":
    main()
