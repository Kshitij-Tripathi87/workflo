"""Independent challenge verifier for an administrator-provisioned managed signer.

Runs no receipt publisher, creates no signing keys, and requires explicit approval
metadata. Backend audit review is a separate closure gate.
"""
import argparse
import hashlib
import json
import os
import secrets
import stat
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    PublicFormat,
    load_pem_public_key,
)

DOMAIN = b"WORKFLO-M1-DEPLOYMENT-ASSURANCE-SIGNER-CHALLENGE-v1\0"
WRAPPER = Path("/var/lib/workflo-m1-rehearsal/private/sign-message")
PUBLIC = WRAPPER.parent / "public.pem"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def protected(path, mode):
    metadata = path.lstat()
    if metadata.st_uid != 0 or stat.S_IMODE(metadata.st_mode) != mode or path.is_symlink():
        raise ValueError("unexpected file owner or mode")
    if mode == 0o700 and path == WRAPPER.parent:
        if not stat.S_ISDIR(metadata.st_mode):
            raise ValueError("expected a protected directory")
    elif not stat.S_ISREG(metadata.st_mode):
        raise ValueError("expected a regular protected file")


def must_reject(key, signature, message):
    try:
        key.verify(signature, message)
    except InvalidSignature:
        return
    raise ValueError("negative signature challenge unexpectedly passed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if os.name != "posix":
            raise ValueError("requires the approved Linux publisher host")
        protected(WRAPPER.parent, 0o700)
        protected(WRAPPER, 0o700)
        protected(PUBLIC, 0o600)
        profile = json.loads(args.profile.read_text(encoding="utf-8"))
        for field in ("backend", "key_reference", "runtime_principal", "credential_mechanism",
                      "approval_reference", "public_key_fingerprint", "wrapper_sha256"):
            if not isinstance(profile.get(field), str) or not profile[field]:
                raise ValueError("administrator profile incomplete")
        if profile.get("cost_approved") is not True or profile.get("enabled") is not True:
            raise ValueError("backend approval or enabled state absent")
        if digest(WRAPPER.read_bytes()) != profile["wrapper_sha256"]:
            raise ValueError("wrapper differs from administrator-approved bytes")
        pem = PUBLIC.read_bytes()
        key = load_pem_public_key(pem)
        if not isinstance(key, Ed25519PublicKey):
            raise TypeError("expected Ed25519 public key")
        fingerprint = digest(key.public_bytes(Encoding.Raw, PublicFormat.Raw))
        if fingerprint != profile["public_key_fingerprint"]:
            raise ValueError("trust anchor differs from approved backend key")
        wrong = Ed25519PublicKey.from_public_bytes(bytes.fromhex(
            "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a"))
        if wrong.public_bytes(Encoding.Raw, PublicFormat.Raw) == key.public_bytes(Encoding.Raw, PublicFormat.Raw):
            raise ValueError("negative-test public anchor equals the managed key")
        checks = []
        for _ in range(2):
            message = DOMAIN + secrets.token_bytes(32) + bytes.fromhex(digest(
                profile["key_reference"].encode("utf-8"))) + datetime.now(UTC).isoformat().encode("ascii")
            response = subprocess.run([str(WRAPPER)], input=message, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, timeout=20, check=False)
            if response.returncode != 0 or len(response.stdout) != 64:
                raise ValueError("signer challenge returned an error or invalid signature length")
            key.verify(response.stdout, message)
            altered = bytes([message[0] ^ 1]) + message[1:]
            must_reject(key, response.stdout, altered)
            must_reject(wrong, response.stdout, message)
            checks.append({"challenge_sha256": digest(message), "signature_sha256": digest(response.stdout),
                           "positive": "PASS", "wrong_message": "REJECTED", "wrong_key": "REJECTED"})
        record = {
            "protocol": "WORKFLO-M1-DEPLOYMENT-ASSURANCE-SIGNER-CHALLENGE-v1",
            "key_reference": profile["key_reference"], "runtime_principal": profile["runtime_principal"],
            "approval_reference": profile["approval_reference"], "public_key_fingerprint": fingerprint,
            "pem_sha256": digest(pem), "wrapper_sha256": profile["wrapper_sha256"],
            "checks": checks, "backend_audit_review": "PENDING_ADMINISTRATOR",
            "receipt_authorization": "BLOCKED_UNTIL_BACKEND_AUDIT_AND_POLICY_REVIEW",
        }
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(record, output, indent=2)
            output.write("\n")
    except (OSError, ValueError, TypeError, KeyError, InvalidSignature, subprocess.SubprocessError):
        print("Managed signer challenge blocked or failed.")
        return 1
    print("Two signature challenges passed. Administrator audit and policy review remain required.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
