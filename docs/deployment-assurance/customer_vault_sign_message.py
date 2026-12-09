#!/usr/bin/env python3
"""Customer-side Vault byte-stream signer. Credentials never leave this process."""
import base64
import json
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE = Path("/var/lib/workflo-m1-rehearsal/customer-signer")
URL = "https://127.0.0.1:18200/v1/transit/sign/m1-receipt"


def main():
    try:
        message = sys.stdin.buffer.read(4097)
        if not 0 < len(message) <= 4096:
            raise ValueError("message size rejected")
        token = (BASE / "private/signer-token").read_text().strip()
        request = urllib.request.Request(
            URL, data=json.dumps({"input": base64.b64encode(message).decode("ascii"),
                                   "key_version": 1, "prehashed": False}).encode(),
            headers={"X-Vault-Token": token, "Content-Type": "application/json"}, method="POST",
        )
        context = ssl.create_default_context(cafile=str(BASE / "config/server.pem"))
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                            urllib.request.HTTPSHandler(context=context))
        with opener.open(request, timeout=10) as response:
            raw = response.read(8193)
        if len(raw) > 8192:
            raise ValueError("provider response too large")
        signature = json.loads(raw)["data"]["signature"]
        prefix = "vault:v1:"
        if not signature.startswith(prefix):
            raise ValueError("unexpected key version")
        value = base64.b64decode(signature[len(prefix):], validate=True)
        if len(value) != 64:
            raise ValueError("invalid signature")
        sys.stdout.buffer.write(value)
        return 0
    except (OSError, ValueError, KeyError, TypeError, urllib.error.URLError):
        sys.stderr.write("Customer managed signing unavailable or request rejected.\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
