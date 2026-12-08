"""Poll one pinned Deployment with read-only credentials and submit signed observations."""
import argparse
import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from secrets import token_urlsafe
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from workflo_schema.contracts.assurance import (
    HEARTBEAT_DOMAIN,
    HEARTBEAT_PATH,
    OBSERVATION_DOMAIN,
    OBSERVATION_PATH,
    DeploymentContract,
    DeploymentObservation,
    ObserverHeartbeat,
    SignedDeploymentObservation,
    SignedObserverHeartbeat,
)
from workflo_schema.contracts.common import format_utc_ms, utc_now_ms

from workflo_worker_host.deployment_adapter import KubernetesDeployment, TargetMismatch


async def observe_once(adapter, client, key, contract, version, previous):
    action, resource_version, image, ready = await adapter.observe()
    timestamp = datetime.now(UTC)
    heartbeat = ObserverHeartbeat(
        project_id=adapter.project_id, observer_id=contract.observer_id, key_version=version,
        contract_id=contract.contract_id, contract_version=contract.version, contract_digest=contract.digest(),
        target=adapter.target, issued_at=format_utc_ms(timestamp),
        expires_at=format_utc_ms(timestamp + timedelta(seconds=20)), nonce=token_urlsafe(32),
    )
    pulse = SignedObserverHeartbeat(
        heartbeat=heartbeat, signature=key.sign(heartbeat.signing_bytes(HEARTBEAT_DOMAIN)).hex(),
    )
    response = await client.post(HEARTBEAT_PATH, content=pulse.model_dump_json(),
                                 headers={"Content-Type": "application/json"})
    response.raise_for_status()
    snapshot = action, resource_version
    if not action or snapshot == previous:
        return previous
    observation = DeploymentObservation(
        project_id=adapter.project_id, action_id=action, observer_id=contract.observer_id, key_version=version,
        target=adapter.target, resource_version=resource_version, observed_at=utc_now_ms(), nonce=token_urlsafe(32),
        image=image, rollout_ready=ready,
    )
    signed = SignedDeploymentObservation(
        observation=observation, signature=key.sign(observation.signing_bytes(OBSERVATION_DOMAIN)).hex(),
    )
    response = await client.post(OBSERVATION_PATH, content=signed.model_dump_json(),
                                 headers={"Content-Type": "application/json"})
    if response.status_code == 409:
        # The marker can be visible before the worker's acknowledgement commits.
        return previous
    response.raise_for_status()
    return snapshot

async def run(args):
    url = urlsplit(args.control_plane)
    if (url.scheme != "https" or not url.hostname or url.username or url.password
            or url.path not in {"", "/"} or url.query or url.fragment):
        raise ValueError("expected the HTTPS control-plane origin")
    key = load_pem_private_key(args.private_key.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise TypeError("observer key must be Ed25519")
    contract = DeploymentContract.model_validate_json(args.contract.read_bytes())
    adapter = KubernetesDeployment(endpoint=args.kubernetes, project_id=args.project, read_only=True,
                                   target=contract.target,
                                   token_path=args.token_file, ca_path=args.ca_file)
    previous = None
    try:
        async with httpx.AsyncClient(base_url=args.control_plane, timeout=10, trust_env=False) as client:
            while True:
                try:
                    previous = await observe_once(adapter, client, key, contract, args.key_version, previous)
                except (httpx.TransportError, TargetMismatch, OSError):
                    if args.once:
                        raise
                if args.once:
                    break
                await asyncio.sleep(3)
    finally:
        await adapter.close()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--key-version", required=True, type=int)
    parser.add_argument("--control-plane", required=True)
    parser.add_argument("--kubernetes", required=True)
    parser.add_argument("--contract", required=True, type=Path)
    parser.add_argument("--token-file", required=True, type=Path)
    parser.add_argument("--ca-file", required=True, type=Path)
    parser.add_argument("--private-key", required=True, type=Path)
    parser.add_argument("--once", action="store_true")
    asyncio.run(run(parser.parse_args()))

if __name__ == "__main__":
    main()
