"""Host-only graph consumer. Never evaluate user code or transfer credentials."""

import asyncio
import time
from uuid import UUID, uuid4

import httpx
from cryptography.exceptions import InvalidSignature
from workflo_schema.contracts.agent_graph import (
    Completion,
    ManifestNode,
    Ticket,
    evaluate,
    ticket_message,
)
from workflo_schema.contracts.canonical import model_digest


def verify(client, graph_id: UUID, envelope: dict) -> Ticket:
    try:
        kid = envelope["key_id"]
        ticket = Ticket.model_validate(envelope["ticket"])
        client.assignment_public_keys[kid].verify(
            bytes.fromhex(envelope["signature"]), ticket_message(kid, ticket)
        )
    except (InvalidSignature, KeyError, ValueError, TypeError) as error:
        raise ValueError("untrusted graph assignment") from error
    now = time.time()
    if (
        ticket.graph_id != graph_id
        or str(ticket.project_id) != client.project_id
        or str(ticket.task.runner_id) != client.runner_id
        or not now < ticket.expires <= now + 65
    ):
        raise ValueError("stale or misdirected graph assignment")
    return ticket


def check_manifest(root, digest):
    """Only read operator-staged, content-addressed regular files. Never return bytes."""
    import hashlib
    import json
    import os
    import re
    import stat
    from pathlib import Path

    if not root or not Path(root).is_absolute() or not hasattr(os, "O_NOFOLLOW"):
        raise ValueError("private manifest directory required")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ValueError("invalid digest")
    directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fd = os.open(
            digest.removeprefix("sha256:"),
            os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
            dir_fd=directory,
        )
    finally:
        os.close(directory)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("expected regular file")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            data = stream.read(262145)
    finally:
        os.close(fd)
    if len(data) > 262144 or "sha256:" + hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("manifest unavailable or mismatched")

    def reject(_):
        raise ValueError("non-JSON constant")

    try:
        return isinstance(json.loads(data.decode("utf-8"), parse_constant=reject), dict)
    except (ValueError, RecursionError):
        return False


async def discover_one(client, *, org, policy, root=None):
    response = await client.request(
        "/v2/agent-graphs/discover",
        {
            "schema_version": "2",
            "org_id": org,
            "policy_digest": policy,
            "manifests": bool(root),
        },
    )
    if response.status_code == 204:
        return None
    response.raise_for_status()
    return await run_one(
        client, UUID(response.json()["graph_id"]), org=org, policy=policy, root=root
    )


async def watch(client, **pins):
    import sys

    delay = 1
    while True:
        try:
            result = await discover_one(client, **pins)
        except (
            httpx.TransportError,
            httpx.HTTPStatusError,
            OSError,
            ValueError,
        ) as exc:
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in (
                401,
                403,
            ):
                raise
            print(
                "Dispatch unavailable or rejected. Retrying.",
                file=sys.stderr,
                flush=True,
            )
            await asyncio.sleep(delay)
            delay = min(30, delay * 2)
            continue
        delay = 1
        if result:
            print(result.model_dump_json(), flush=True)
        else:
            await asyncio.sleep(3)


async def run_one(
    client,
    graph_id: UUID,
    *,
    claim_key: str | None = None,
    org=None,
    policy=None,
    root=None,
):
    """Pull one ready node. Caller can reuse a claim key after a lost response."""
    path = f"/v2/agent-graphs/{UUID(str(graph_id))}"
    response = await client.request(
        path + "/claim",
        {"schema_version": "2", **({"manifests": True} if root else {})},
        claim_key or uuid4().hex,
    )
    if response.status_code == 204:
        return None
    response.raise_for_status()
    ticket = verify(client, graph_id, response.json())
    if (org is not None and org != str(ticket.org_id)) or (
        policy is not None
        and (
            policy != ticket.admission.policy_digest
            or policy != model_digest(ticket.policy)
        )
    ):
        raise ValueError("unexpected organization or policy")
    valid = None
    if isinstance(ticket.task, ManifestNode):
        valid = check_manifest(root, ticket.task.input_digest)
    completion = Completion(
        schema_version="2",
        ticket_digest=model_digest(ticket),
        result=evaluate(ticket, manifest_ok=valid),
    )
    reply = await client.request(path + "/complete", completion.model_dump(mode="json"))
    reply.raise_for_status()
    if reply.json() != {
        "task": ticket.task.name,
        "artifact_digest": completion.result.artifact_digest,
    }:
        raise ValueError("unconfirmed completion")
    return completion


async def consume(graph_id: UUID | None, env, continuous=False):
    """Execute a single bounded task with explicitly pinned local configuration."""
    import ssl

    from .control import ControlClient
    from .dev_enroll import _origin
    from .dev_runner import _assignment_keyring, _private_key, _required, _uuid

    origin = _origin(_required(env, "WORKFLO_CONTROL_ORIGIN"))
    tls = ssl.create_default_context(cafile=env.get("WORKFLO_CONTROL_CA_FILE"))
    async with httpx.AsyncClient(
        base_url=origin, verify=tls, trust_env=False, follow_redirects=False, timeout=15
    ) as http:
        client = ControlClient(
            http,
            _uuid(env, "WORKFLO_RUNNER_ID"),
            _uuid(env, "WORKFLO_PROJECT_ID"),
            _private_key(env, "WORKFLO_RUNNER_KEY_FILE"),
            _assignment_keyring(_required(env, "WORKFLO_ASSIGNMENT_PUBLIC_KEYS_JSON")),
        )
        pins = {
            "org": _uuid(env, "WORKFLO_ORG_ID"),
            "policy": _required(env, "WORKFLO_POLICY_DIGEST"),
            "root": env.get("WORKFLO_GRAPH_INPUT_DIR"),
        }
        if continuous:
            return await watch(client, **pins)
        if graph_id is None:
            return await discover_one(client, **pins)
        return await run_one(client, graph_id, **pins)


def main():
    import argparse
    import os

    parser = argparse.ArgumentParser(description="Process enrolled graph tasks")
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("graph_id", type=UUID, nargs="?")
    modes.add_argument("--next", action="store_true")
    modes.add_argument("--watch", action="store_true")
    args = parser.parse_args()
    try:
        completion = asyncio.run(consume(args.graph_id, os.environ, args.watch))
    except (httpx.HTTPError, OSError, ValueError, RuntimeError):
        parser.exit(
            1,
            "Graph task rejected or unavailable. Inspect the graph before retrying.\n",
        )
    print(completion.model_dump_json() if completion else "null")


if __name__ == "__main__":
    main()
