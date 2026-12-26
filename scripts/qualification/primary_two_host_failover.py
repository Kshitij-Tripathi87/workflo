#!/usr/bin/env python3
"""Run three real primary-to-standby lease-expiry cycles on host A."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import ssl
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "worker" / "src"))
sys.path.insert(0, str(ROOT / "packages" / "workflo-schema" / "src"))

import httpx
from workflo_schema.contracts.agent_graph import Completion, Graph, Node, evaluate
from workflo_schema.contracts.canonical import digest_of, model_digest
from workflo_schema.contracts.dispatch import Admission, Admitted, Policy
from workflo_worker_host.agent_graph import verify as verify_graph_ticket
from workflo_worker_host.control import ControlClient
from workflo_worker_host.dev_runner import _assignment_keyring, _private_key, _uuid

_SHA40 = re.compile(r"^[0-9a-f]{40}$")


def machine_fingerprint() -> str:
    """Hash the Linux machine-id; never put the raw machine-id in evidence."""
    for candidate in (Path("/etc/machine-id"), Path("/var/lib/dbus/machine-id")):
        try:
            raw = candidate.read_text(encoding="ascii").strip()
        except OSError:
            continue
        if re.fullmatch(r"[0-9a-fA-F]{32}", raw):
            return hashlib.sha256(b"workflo-two-host-v1:" + raw.lower().encode()).hexdigest()
    raise RuntimeError("Linux machine-id is unavailable; host identity cannot be qualified")


def required(env: dict[str, str], key: str) -> str:
    value = env.get(key, "").strip()
    if not value:
        raise RuntimeError(f"required qualification setting is missing: {key}")
    return value


def validate_qualification_commit(commit: str, checked_out_commit: str) -> str:
    normalized = commit.lower()
    checked_out = checked_out_commit.lower()
    if not _SHA40.fullmatch(normalized) or normalized == "0" * 40:
        raise RuntimeError("A full, non-zero, lowercase commit SHA is required")
    if not _SHA40.fullmatch(checked_out) or normalized != checked_out:
        raise RuntimeError("Qualification commit must equal the exact workflow checkout SHA")
    return normalized


def validate_distinct_host_pair(
    primary_host: str,
    standby_host: str,
    primary_runner: str,
    standby_runner: str,
) -> None:
    values = (primary_host, standby_host, primary_runner, standby_runner)
    if any(not value.strip() for value in values):
        raise RuntimeError("Both host fingerprints and runner IDs are required")
    if primary_host == standby_host:
        raise RuntimeError("Primary and standby host fingerprints must differ")
    if primary_runner.lower() == standby_runner.lower():
        raise RuntimeError("Primary and standby runner IDs must differ")


def validate_takeover_history(
    task: dict,
    primary_runner: str,
    standby_runner: str,
    *,
    final: bool = False,
) -> list[dict]:
    history = task.get("history")
    if task.get("generation") != 2 or not isinstance(history, list) or len(history) != 2:
        raise RuntimeError(f"Expected exactly two lease generations, got task={task!r}")
    if history[0].get("runner_id") != primary_runner or history[0].get("status") != "expired":
        raise RuntimeError(f"Primary generation 1 was not recorded as expired: {history[0]!r}")
    if history[1].get("runner_id") != standby_runner:
        raise RuntimeError(f"Generation 2 was not claimed by the authorized standby: {history[1]!r}")
    allowed = ("completed",) if final else ("leased", "completed")
    if history[1].get("status") not in allowed:
        raise RuntimeError(f"Unexpected standby generation 2 status: {history[1]!r}")
    return history


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def get_graph(user: httpx.AsyncClient, graph_id: str, org: str, project: str) -> dict:
    response = await user.get(
        f"/v2/agent-graphs/{graph_id}",
        params={"org": org, "project": project},
    )
    response.raise_for_status()
    value = response.json()
    if not isinstance(value, dict) or str(value.get("id")) != graph_id:
        raise RuntimeError("Control Plane returned an unexpected graph identity")
    return value


async def poll_standby_claim(
    user: httpx.AsyncClient,
    graph_id: str,
    org: str,
    project: str,
    standby_runner: str,
    deadline: float,
) -> dict:
    while time.monotonic() < deadline:
        graph = await get_graph(user, graph_id, org, project)
        tasks = graph.get("tasks")
        if not isinstance(tasks, list) or len(tasks) != 1:
            raise RuntimeError("Failover graph task count changed")
        task = tasks[0]
        history = task.get("history", [])
        if (
            task.get("generation") >= 2
            and len(history) >= 2
            and history[1].get("runner_id") == standby_runner
        ):
            return graph
        await asyncio.sleep(2)
    raise TimeoutError(f"Standby {standby_runner} did not claim generation 2 before deadline")


async def poll_graph_complete(
    user: httpx.AsyncClient, graph_id: str, org: str, project: str, deadline: float
) -> dict:
    while time.monotonic() < deadline:
        graph = await get_graph(user, graph_id, org, project)
        tasks = graph.get("tasks", [])
        if graph.get("state") == "completed" and len(tasks) == 1:
            if tasks[0].get("generation") == 2 and tasks[0].get("history", [])[-1].get("status") == "completed":
                return graph
        await asyncio.sleep(1)
    raise TimeoutError(f"Graph {graph_id} did not complete after standby takeover")


async def one_cycle(
    *,
    user: httpx.AsyncClient,
    runner_http: httpx.AsyncClient,
    env: dict[str, str],
    policy: Policy,
    policy_digest: str,
    org: str,
    project: str,
    commit: str,
    primary_runner: str,
    standby_runner: str,
    cycle: int,
    claim_deadline_seconds: int,
) -> dict:
    # Admit a separate parent attempt on every cycle. This keeps graph idempotency
    # and attempt uniqueness isolated instead of reusing state from the prior cycle.
    admission = Admission(
        schema_version="2",
        project_id=UUID(project),
        commit=commit,
        profile=policy.profile,
        repository=policy.repository,
        pool=policy.pool,
        policy_digest=policy_digest,
    )
    idempotency_key = str(uuid4())
    response = await user.post(
        "/v2/runs",
        params={"org": org},
        json=admission.model_dump(mode="json"),
        headers={"Idempotency-Key": idempotency_key},
    )
    response.raise_for_status()
    admitted = Admitted.model_validate(response.json())
    if admitted.state != "ADMITTED":
        raise RuntimeError("Parent run was not admitted")

    graph_spec = Graph(
        schema_version="2",
        standby=UUID(standby_runner),
        nodes=[
            Node(
                name="failover",
                runner_id=UUID(primary_runner),
                kind="source-binding",
                needs=[],
            )
        ],
    )
    schedule_key = str(uuid4())
    scheduled = await user.post(
        f"/v2/runs/{admitted.run_id}/agent-graphs",
        params={"org": org, "project": project},
        json=graph_spec.model_dump(mode="json"),
        headers={"Idempotency-Key": schedule_key},
    )
    scheduled.raise_for_status()
    graph_id = str(scheduled.json().get("id", ""))
    UUID(graph_id)

    control = ControlClient(
        runner_http,
        UUID(primary_runner),
        UUID(project),
        _private_key(env, "WORKFLO_RUNNER_KEY_FILE"),
        _assignment_keyring(required(env, "WORKFLO_ASSIGNMENT_PUBLIC_KEYS_JSON")),
    )
    claim = await control.request(
        f"/v2/agent-graphs/{graph_id}/claim",
        {"schema_version": "2"},
    )
    if claim.status_code != 200:
        raise RuntimeError(f"Primary could not claim generation 1: HTTP {claim.status_code}")
    primary_ticket = verify_graph_ticket(control, UUID(graph_id), claim.json())
    if primary_ticket.generation != 1 or str(primary_ticket.task.runner_id) != primary_runner:
        raise RuntimeError("Primary claim was not generation 1 for the expected runner")

    stale_completion = Completion(
        schema_version="2",
        ticket_digest=model_digest(primary_ticket),
        result=evaluate(primary_ticket),
    )
    lease_expiry = int(primary_ticket.expires)

    # The host-B watch process independently polls the same Control Plane. It
    # must claim after the primary's 60-second lease expires; no local shortcut
    # or direct database mutation is used by this qualification.
    graph_after_takeover = await poll_standby_claim(
        user,
        graph_id,
        org,
        project,
        standby_runner,
        time.monotonic() + claim_deadline_seconds,
    )
    # This is the time Host A first observed generation 2, not the hidden
    # instant at which Host B claimed it and not the later completion time.
    generation_two_observed_epoch = int(time.time())
    task = graph_after_takeover["tasks"][0]
    history = validate_takeover_history(
        task, primary_runner, standby_runner, final=False
    )

    # Replay the original signed primary completion after generation 2 is
    # bound to the standby. It must not be accepted by the Control Plane.
    stale = await control.request(
        f"/v2/agent-graphs/{graph_id}/complete",
        stale_completion.model_dump(mode="json"),
    )
    if stale.status_code not in (403, 409):
        raise RuntimeError(f"Stale primary completion was not fenced: HTTP {stale.status_code}")
    stale_status = stale.status_code

    completed = await poll_graph_complete(
        user, graph_id, org, project, time.monotonic() + 45
    )
    final_task = completed["tasks"][0]
    final_history = validate_takeover_history(
        final_task, primary_runner, standby_runner, final=True
    )

    return {
        "cycle": cycle,
        "run_id": str(admitted.run_id),
        "attempt_id": str(admitted.attempt_id),
        "graph_id": graph_id,
        "primary_lease_generation": 1,
        "primary_lease_expires_epoch": lease_expiry,
        "standby_generation_2_observed_epoch": generation_two_observed_epoch,
        "observed_after_expiry_seconds": max(0, generation_two_observed_epoch - lease_expiry),
        "standby_lease_generation": 2,
        "standby_runner_id": standby_runner,
        "primary_runner_id": primary_runner,
        "primary_history_status": final_history[0]["status"],
        "standby_history_status": final_history[1]["status"],
        "stale_primary_completion_http_status": stale_status,
        "final_graph_state": completed["state"],
        "final_task_state": final_task["state"],
        "completed_at": iso_now(),
    }


async def main_async(args: argparse.Namespace) -> dict:
    env = dict(os.environ)
    primary_host = required(env, "WORKFLO_HOST_ID")
    expected_standby_host = required(env, "WORKFLO_STANDBY_HOST_ID")
    actual_primary_host = machine_fingerprint()
    if actual_primary_host != primary_host:
        raise RuntimeError("WORKFLO_HOST_ID does not match this host's machine-id fingerprint")
    org = str(_uuid(env, "WORKFLO_ORG_ID"))
    project = str(_uuid(env, "WORKFLO_PROJECT_ID"))
    primary_runner = str(_uuid(env, "WORKFLO_RUNNER_ID"))
    standby_runner = str(_uuid(env, "WORKFLO_STANDBY_RUNNER_ID"))
    validate_distinct_host_pair(
        primary_host, expected_standby_host, primary_runner, standby_runner
    )

    commit = validate_qualification_commit(
        args.commit_sha, required(env, "WORKFLO_QUALIFICATION_CHECKOUT_SHA")
    )
    token = required(env, "WORKFLO_TWO_HOST_SHARED_TOKEN")
    origin = required(env, "WORKFLO_CONTROL_ORIGIN")
    if not origin.startswith("https://"):
        raise RuntimeError("Two-host qualification requires HTTPS")
    ca_file = env.get("WORKFLO_CONTROL_CA_FILE") or None
    tls = ssl.create_default_context(cafile=ca_file)

    user_timeout = httpx.Timeout(20.0, connect=8.0)
    async with httpx.AsyncClient(
        base_url=origin,
        verify=tls,
        trust_env=False,
        follow_redirects=False,
        timeout=user_timeout,
        headers={"Authorization": "Bearer " + token, "Accept": "application/json"},
    ) as user, httpx.AsyncClient(
        base_url=origin,
        verify=tls,
        trust_env=False,
        follow_redirects=False,
        timeout=15,
    ) as runner_http:
        pin_response = await user.get(
            f"/v2/projects/{project}/policy",
            params={"org": org},
        )
        pin_response.raise_for_status()
        pin = pin_response.json()
        policy = Policy.model_validate(pin["policy"])
        policy_digest = digest_of(policy.model_dump(mode="json"))
        if policy_digest != pin.get("digest"):
            raise RuntimeError("Current project policy digest failed verification")
        if policy.repository == "":
            raise RuntimeError("Project policy has no pinned repository")

        cycles = []
        for index in range(1, args.repeats + 1):
            cycles.append(
                await one_cycle(
                    user=user,
                    runner_http=runner_http,
                    env=env,
                    policy=policy,
                    policy_digest=policy_digest,
                    org=org,
                    project=project,
                    commit=commit,
                    primary_runner=primary_runner,
                    standby_runner=standby_runner,
                    cycle=index,
                    claim_deadline_seconds=args.claim_deadline_seconds,
                )
            )
        return {
            "schema_version": "workflo.two-host-failover.v1",
            "qualification": "two-host-standby-takeover",
            "started_at": args.started_at,
            "completed_at": iso_now(),
            "repeat_count": args.repeats,
            "passed_cycles": len(cycles),
            "passed": len(cycles) == 3,
            "primary_host_id": primary_host,
            "primary_machine_fingerprint": actual_primary_host,
            "primary_runner_name": env.get("WORKFLO_ACTION_RUNNER_NAME", ""),
            "primary_runner_id": primary_runner,
            "standby_host_id": expected_standby_host,
            "standby_runner_name": required(env, "WORKFLO_STANDBY_RUNNER_NAME"),
            "standby_runner_id": standby_runner,
            "control_plane_origin_host": httpx.URL(origin).host,
            "commit_sha": commit,
            "policy_digest": policy_digest,
            "cycles": cycles,
            "qualification_boundary": (
                "The host IDs are SHA-256 fingerprints of independently provisioned Linux machine-id values. "
                "The workflow's dedicated self-hosted labels must be attached to separate physical machines; "
                "machine-id fingerprints alone do not prove distinct chassis or hypervisors."
            ),
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="Three-repeat physical two-host failover qualification")
    parser.add_argument("--commit-sha", required=True)
    parser.add_argument("--repeats", type=int, choices=(3,), default=3)
    parser.add_argument("--claim-deadline-seconds", type=int, default=150)
    parser.add_argument("--output", type=Path, default=Path("two-host-failover.json"))
    parser.add_argument("--started-at", default=iso_now())
    args = parser.parse_args()
    if not 60 <= args.claim_deadline_seconds <= 240:
        parser.error("--claim-deadline-seconds must be between 60 and 240")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        report = asyncio.run(main_async(args))
    except Exception as exc:
        report = {
            "schema_version": "workflo.two-host-failover.v1",
            "passed": False,
            "error_type": type(exc).__name__,
            "error": str(exc),
            "completed_at": iso_now(),
        }
        args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2, sort_keys=True), file=sys.stderr)
        return 1
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
