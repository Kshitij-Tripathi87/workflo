"""Provision the approved local customer Vault sandbox. Never print credentials."""
import base64
import hashlib
import json
import os
import ssl
import subprocess
import time
import urllib.request
from pathlib import Path

BASE = Path("/var/lib/workflo-m1-rehearsal/customer-signer")
PRIVATE = BASE / "private"
EVIDENCE = BASE / "evidence"
NAME = "workflo-customer-vault"
KEY = "m1-receipt"


def run(*args, data=None):
    return subprocess.run(args, input=data, capture_output=True, check=True).stdout


def vault(*args, token=None, data=None):
    command = ["docker", "exec", "-i", "-e", "VAULT_ADDR=https://127.0.0.1:8200",
               "-e", "VAULT_CACERT=/vault/config/server.pem"]
    if token:
        # Credential passes through stdin to a short-lived process, never its argv.
        command.extend([NAME, "sh", "-c",
                        'read -r VAULT_TOKEN; export VAULT_TOKEN; exec vault "$@"', "sh", *args])
        data = token.encode() + b"\n" + (data or b"")
    else:
        command.extend([NAME, "vault", *args])
    return run(*command, data=data)


def save(path, content, mode=0o600):
    path.write_bytes(content)
    path.chmod(mode)


def main():
    os.umask(0o077)
    if (PRIVATE / "bootstrap.json").exists():
        if (EVIDENCE / "signer-profile.json").exists():
            raise SystemExit("Existing customer signer retained; refusing reprovisioning.")
        configure(json.loads((PRIVATE / "bootstrap.json").read_text()))
        return
    for directory in (BASE, PRIVATE, EVIDENCE, BASE / "config", BASE / "storage", BASE / "audit"):
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    cert, key = BASE / "config/server.pem", PRIVATE / "tls-key.pem"
    run("openssl", "req", "-x509", "-newkey", "rsa:3072", "-sha256", "-nodes", "-days", "7",
        "-subj", "/CN=workflo-customer-vault", "-addext", "subjectAltName=DNS:workflo-customer-vault,IP:127.0.0.1",
        "-keyout", str(key), "-out", str(cert))
    save(BASE / "config/server-key.pem", key.read_bytes())
    save(BASE / "config/server.hcl", b'''ui = false
disable_mlock = true
storage "file" { path = "/vault/storage" }
listener "tcp" {
  address = "0.0.0.0:8200"
  tls_cert_file = "/vault/config/server.pem"
  tls_key_file = "/vault/config/server-key.pem"
}
api_addr = "https://127.0.0.1:18200"
''')
    image = json.loads(run("docker", "image", "inspect", "hashicorp/vault:1.21"))[0]["RepoDigests"][0]
    # Vault runs as the image's vault user. Only its own storage, audit and TLS directories are mounted.
    uid = run("docker", "run", "--rm", "--entrypoint", "id", image, "-u", "vault").decode().strip()
    for directory in (BASE / "storage", BASE / "audit", BASE / "config"):
        for path in [directory, *directory.iterdir()]:
            os.chown(path, int(uid), int(uid))
    run("docker", "run", "-d", "--name", NAME, "--restart", "no",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--user", uid, "--memory", "256m", "--cpus", "0.5", "--pids-limit", "128",
        "-p", "127.0.0.1:18200:8200",
        "-v", f"{BASE / 'config'}:/vault/config:ro",
        "-v", f"{BASE / 'storage'}:/vault/storage",
        "-v", f"{BASE / 'audit'}:/vault/audit",
        "--entrypoint", "/bin/vault", image, "server", "-config=/vault/config/server.hcl")
    for _ in range(30):
        try:
            response = run("docker", "exec", "-e", "VAULT_ADDR=https://127.0.0.1:8200",
                           "-e", "VAULT_CACERT=/vault/config/server.pem", NAME,
                           "vault", "status", "-format=json")
        except subprocess.CalledProcessError as error:
            response = error.stdout
        try:
            status = json.loads(response)
            if status.get("initialized") is False:
                break
        except ValueError:
            pass
        time.sleep(1)
    bootstrap = json.loads(vault("operator", "init", "-key-shares=1", "-key-threshold=1", "-format=json"))
    save(PRIVATE / "bootstrap.json", json.dumps(bootstrap).encode())
    configure(bootstrap)


def configure(bootstrap):
    context = ssl.create_default_context(cafile=str(BASE / "config/server.pem"))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                        urllib.request.HTTPSHandler(context=context))
    request = urllib.request.Request("https://127.0.0.1:18200/v1/sys/unseal",
                                    data=json.dumps({"key": bootstrap["unseal_keys_b64"][0]}).encode(),
                                    headers={"Content-Type": "application/json"}, method="POST")
    with opener.open(request, timeout=10) as response:
        if json.load(response)["sealed"]:
            raise ValueError("customer Vault remains sealed")
    root = bootstrap["root_token"]
    vault("audit", "enable", "file", "file_path=/vault/audit/events.json", token=root)
    vault("secrets", "enable", "transit", token=root)
    vault("write", "transit/keys/" + KEY, "type=ed25519", "exportable=false",
          "allow_plaintext_backup=false", token=root)
    policy = b'path "transit/sign/m1-receipt" { capabilities = ["update"] }\n'
    vault("policy", "write", "m1-sign-only", "-", token=root, data=policy)
    identity = json.loads(vault("token", "create", "-policy=m1-sign-only", "-no-default-policy",
                               "-ttl=1h", "-explicit-max-ttl=1h", "-format=json", token=root))
    save(PRIVATE / "signer-token", identity["auth"]["client_token"].encode())
    metadata = json.loads(vault("read", "-format=json", "transit/keys/" + KEY, token=root))["data"]
    if metadata["exportable"] or metadata["allow_plaintext_backup"] or metadata["type"] != "ed25519":
        raise ValueError("unexpected key custody properties")
    raw = base64.b64decode(metadata["keys"]["1"]["public_key"], validate=True)
    der = bytes.fromhex("302a300506032b6570032100") + raw
    public = run("openssl", "pkey", "-pubin", "-inform", "DER", "-outform", "PEM", data=der)
    shared = Path("/var/lib/workflo-m1-rehearsal/private")
    save(shared / "public.pem", public)
    profile = {
        "backend": "customer-local-vault-transit", "key_reference": "transit/keys/m1-receipt/1",
        "runtime_principal": identity["auth"]["accessor"], "credential_mechanism": "vault-policy-token-1h",
        "approval_reference": "owner-chat-local-Vault-customer-sandbox",
        "cost_approved": True, "enabled": True, "public_key_fingerprint": hashlib.sha256(raw).hexdigest(),
        "image": json.loads(run("docker", "inspect", NAME))[0]["Config"]["Image"],
        "exportable": False, "allow_plaintext_backup": False,
        "production_custody_qualified": False,
    }
    save(EVIDENCE / "signer-profile.json", json.dumps(profile, indent=2).encode())
    # Retain bootstrap only inside customer private storage for explicit local unseal and cleanup.
    print(json.dumps(profile, indent=2))


if __name__ == "__main__":
    main()
