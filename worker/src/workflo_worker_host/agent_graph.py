"""Host-only graph consumer. Never evaluate user code or transfer credentials."""

import time
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidSignature
from workflo_schema.contracts.agent_graph import (
    Completion,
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


async def run_one(
    client, graph_id: UUID, *, claim_key: str | None = None, org=None, policy=None
):
    """Pull one ready node. Caller can reuse a claim key after a lost response."""
    path = f"/v2/agent-graphs/{UUID(str(graph_id))}"
    response = await client.request(
        path + "/claim", {"schema_version": "2"}, claim_key or uuid4().hex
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
    completion = Completion(
        schema_version="2", ticket_digest=model_digest(ticket), result=evaluate(ticket)
    )
    reply = await client.request(path + "/complete", completion.model_dump(mode="json"))
    reply.raise_for_status()
    if reply.json() != {
        "task": ticket.task.name,
        "artifact_digest": completion.result.artifact_digest,
    }:
        raise ValueError("unconfirmed completion")
    return completion


async def consume(graph_id: UUID, env):
    """Execute a single bounded task with explicitly pinned local configuration."""
    import ssl

    import httpx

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
        return await run_one(
            client,
            graph_id,
            org=_uuid(env, "WORKFLO_ORG_ID"),
            policy=_required(env, "WORKFLO_POLICY_DIGEST"),
        )


def main():
    import argparse
    import asyncio
    import os

    import httpx

    parser = argparse.ArgumentParser(
        description="Process one ready advisory graph task"
    )
    parser.add_argument("graph_id", type=UUID)
    args = parser.parse_args()
    try:
        completion = asyncio.run(consume(args.graph_id, os.environ))
    except (httpx.HTTPError, OSError, ValueError, RuntimeError):
        parser.exit(
            1,
            "Graph task rejected or unavailable. Inspect the graph before retrying.\n",
        )
    print(completion.model_dump_json() if completion else "null")


if __name__ == "__main__":
    main()
