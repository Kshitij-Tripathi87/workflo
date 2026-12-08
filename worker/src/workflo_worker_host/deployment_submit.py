"""Sign a typed deployment intent with the agent key and submit it over HTTPS."""
import argparse
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from workflo_schema.contracts.assurance import (
    ACTION_PATH,
    INTENT_DOMAIN,
    DeploymentIntent,
    SignedDeploymentIntent,
)
from workflo_schema.m1_files import read_regular


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--control-plane", required=True)
    parser.add_argument("--intent", required=True, type=Path)
    parser.add_argument("--private-key", required=True, type=Path)
    args = parser.parse_args()
    try:
        url = urlsplit(args.control_plane)
        if (url.scheme != "https" or not url.hostname or url.username or url.password
                or url.path not in {"", "/"} or url.query or url.fragment):
            raise ValueError("expected the HTTPS control-plane origin")
        intent = DeploymentIntent.model_validate_json(read_regular(args.intent, 65536))
        key = load_pem_private_key(read_regular(args.private_key, 16384), password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise TypeError("expected an Ed25519 agent key")
        signed = SignedDeploymentIntent(intent=intent, signature=key.sign(intent.signing_bytes(INTENT_DOMAIN)).hex())
        with httpx.Client(base_url=args.control_plane, timeout=10, trust_env=False) as client:
            response = client.post(ACTION_PATH, content=signed.model_dump_json(),
                                   headers={"Content-Type": "application/json"})
            response.raise_for_status()
            print(response.json()["action_id"])
    except httpx.HTTPStatusError as exc:
        print(f"Deployment request rejected (HTTP {exc.response.status_code}).")
        return 1
    except (OSError, ValueError, TypeError, KeyError, httpx.TransportError):
        print("Deployment request could not be submitted.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
