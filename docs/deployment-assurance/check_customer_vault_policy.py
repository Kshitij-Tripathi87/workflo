"""Verify customer sign-only policy boundaries without returning credential data."""
import json
import ssl
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

BASE = Path("/var/lib/workflo-m1-rehearsal/customer-signer")
WRAPPER = Path("/var/lib/workflo-m1-rehearsal/private/sign-message")


def main():
    token = (BASE / "private/signer-token").read_text().strip()
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=str(BASE / "config/server.pem"))),
    )
    results = []
    for method, path, body in (
        ("GET", "transit/export/signing-key/m1-receipt", None),
        ("POST", "transit/keys/m1-receipt/rotate", {}),
        ("POST", "transit/keys/unrelated", {"type": "ed25519"}),
        ("POST", "sys/policies/acl/unrelated", {"policy": ""}),
    ):
        request = urllib.request.Request("https://127.0.0.1:18200/v1/" + path, method=method,
                                        headers={"X-Vault-Token": token, "Content-Type": "application/json"},
                                        data=json.dumps(body).encode() if body is not None else None)
        try:
            with opener.open(request, timeout=10):
                raise ValueError("sign-only credential unexpectedly authorized administration")
        except urllib.error.HTTPError as error:
            if error.code != 403:
                raise
        results.append({"path": path, "method": method, "result": "DENIED_403"})
    for length in (0, 4097):
        response = subprocess.run([str(WRAPPER)], input=b"x" * length, capture_output=True, check=False, timeout=15)
        if response.returncode == 0 or response.stdout:
            raise ValueError("invalid message length accepted")
        results.append({"message_length": length, "result": "REJECTED_NO_SIGNATURE"})
    audit_ids = []
    for line in (BASE / "audit/events.json").read_text().splitlines():
        entry = json.loads(line)
        if entry.get("type") == "response":
            request = entry.get("request", {})
            if request.get("path") == "transit/sign/m1-receipt" and not entry.get("error"):
                audit_ids.append(request["id"])
    if len(set(audit_ids)) < 2:
        raise ValueError("missing managed-service signing audit records")
    report = {"checks": results, "sign_request_ids": sorted(set(audit_ids)),
              "custody_scope": "local customer Vault simulation, software-sealed storage"}
    (BASE / "evidence/policy-checks.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
