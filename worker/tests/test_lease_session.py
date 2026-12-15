"""Lease supervision tests: renewal, sequencing, cancellation and fail-closed loss."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from workflo_schema.contracts.canonical import digest_of
from workflo_schema.contracts.dispatch import Admission, Assignment, Policy
from workflo_worker_host.control import (
    ControlClient,
    LeaseCancelled,
    LeaseLost,
    LeaseSession,
    LeaseUnavailable,
)

IMAGE = "sha256:" + "a" * 64
REPOSITORY = "example/finance"
PROFILE = "python-pytest@1.0.0"


def assigned(*, expires_in: int = 60) -> Assignment:
    project = uuid4()
    pool = uuid4()
    policy = Policy(
        schema_version="2",
        repository=REPOSITORY,
        profile=PROFILE,
        image=IMAGE,
        pool=pool,
        queue_limit=50,
        timeout_seconds=300,
    )
    request = Admission(
        schema_version="2",
        project_id=project,
        repository=REPOSITORY,
        commit="a" * 40,
        policy_digest=digest_of(policy.model_dump(mode="json")),
        profile=PROFILE,
        pool=pool,
    )
    return Assignment(
        schema_version="2",
        runner_id=uuid4(),
        project_id=project,
        org_id=uuid4(),
        run_id=uuid4(),
        attempt_id=uuid4(),
        lease_id=uuid4(),
        generation=1,
        expires_at=(datetime.now(UTC) + timedelta(seconds=expires_in)).isoformat(),
        heartbeat_seconds=15,
        nonce="b" * 64,
        request=request,
        policy=policy,
        strict_eligible=False,
    )


def client_for(assignment: Assignment) -> ControlClient:
    return ControlClient(
        SimpleNamespace(base_url=httpx.URL("https://control.test")),
        assignment.runner_id,
        assignment.project_id,
        Ed25519PrivateKey.generate(),
    )


def ok_response(*, cancel: bool = False, teardown: bool = False) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "cancel_requested": cancel,
            "teardown_required": teardown,
            **(
                {}
                if cancel
                else {
                    "lease_expires_at": (
                        datetime.now(UTC) + timedelta(seconds=60)
                    ).isoformat()
                }
            ),
        },
        request=httpx.Request("POST", "https://control.test"),
    )


def test_lease_session_renews_while_serializing_progress_and_artifacts():
    async def scenario():
        assignment = assigned()
        client = client_for(assignment)
        observed: list[tuple[str, int]] = []
        two_heartbeats = asyncio.Event()
        heartbeat_count = 0

        async def request(path, body, key=None):
            nonlocal heartbeat_count
            observed.append((path, body["sequence"]))
            if path.endswith("/heartbeat"):
                heartbeat_count += 1
                if heartbeat_count >= 2:
                    two_heartbeats.set()
            await asyncio.sleep(0.002)
            return ok_response()

        client.request = request  # type: ignore[method-assign]
        session = LeaseSession(client, assignment, heartbeat_interval_seconds=0.01)
        await session.start()
        try:
            await asyncio.gather(
                session.record_progress(IMAGE),
                session.record_artifact("sha256:" + "c" * 64),
            )
            await asyncio.wait_for(two_heartbeats.wait(), timeout=1)
        finally:
            await session.close()

        sequences = [sequence for _, sequence in observed]
        assert len(sequences) >= 4
        assert sequences == list(range(2, 2 + len(sequences)))
        assert sum(path.endswith("/heartbeat") for path, _ in observed) >= 2
        assert any(path.endswith("/events") for path, _ in observed)
        assert any(path.endswith("/artifacts") for path, _ in observed)
        # Closing drains any heartbeat request already accepted by the
        # control plane, so the local sequence matches the last observed ack.
        assert session.sequence == sequences[-1]
        assert not session.lost and not session.cancelled

    asyncio.run(scenario())


def test_background_heartbeat_observes_cancellation_and_blocks_more_work():
    async def scenario():
        assignment = assigned()
        client = client_for(assignment)

        async def request(path, body, key=None):
            return ok_response(cancel=path.endswith("/heartbeat"))

        client.request = request  # type: ignore[method-assign]
        session = LeaseSession(client, assignment, heartbeat_interval_seconds=0.01)
        await session.start()
        try:
            await asyncio.wait_for(session.cancelled_event.wait(), timeout=1)
            with pytest.raises(LeaseCancelled):
                await session.record_progress(IMAGE)
        finally:
            await session.close()

        assert session.cancelled
        assert not session.lost

    asyncio.run(scenario())


def test_preflight_cancellation_reaches_assignment_handler():
    async def scenario():
        assignment = assigned()
        client = client_for(assignment)
        stop = asyncio.Event()
        handled = asyncio.Event()
        observed = {}

        async def claim():
            return assignment

        async def preflight(_assignment, **_kwargs):
            return None

        async def handle(received, lease):
            observed["assignment"] = received
            observed["cancelled"] = lease.cancelled
            observed["shutdown_event"] = lease.shutdown_event
            handled.set()
            stop.set()

        client.claim = claim  # type: ignore[method-assign]
        client.preflight = preflight  # type: ignore[method-assign]
        await client.serve(
            handle,
            stop,
            org_id=assignment.org_id,
            policy_digest=assignment.request.policy_digest,
        )

        assert handled.is_set()
        assert observed == {
            "assignment": assignment,
            "cancelled": True,
            "shutdown_event": stop,
        }

    asyncio.run(scenario())


def test_unconfirmed_heartbeat_marks_lease_lost_and_stops_session():
    async def scenario():
        assignment = assigned()
        client = client_for(assignment)

        async def request(path, body, key=None):
            raise OSError("connection dropped after heartbeat request")

        client.request = request  # type: ignore[method-assign]
        session = LeaseSession(client, assignment, heartbeat_interval_seconds=1)
        with pytest.raises(LeaseLost):
            await session.heartbeat()

        assert session.lost
        with pytest.raises(LeaseLost):
            await session.record_artifact(IMAGE)
        await session.close()

    asyncio.run(scenario())


def test_completion_stops_renewal_and_fences_later_messages():
    async def scenario():
        assignment = assigned()
        client = client_for(assignment)
        observed: list[tuple[str, int]] = []

        async def request(path, body, key=None):
            observed.append((path, body["sequence"]))
            return ok_response(teardown=path.endswith("/complete"))

        client.request = request  # type: ignore[method-assign]
        session = LeaseSession(client, assignment, heartbeat_interval_seconds=1)
        await session.start()
        result = await session.complete(
            "pass",
            source_digest="sha256:" + "a" * 64,
            image_digest=IMAGE,
            report_digest="sha256:" + "b" * 64,
            receipt_digest="sha256:" + "c" * 64,
            pytest_exit_code=0,
            pytest_timed_out=False,
            total=1,
            passed=1,
            failed=0,
            skipped=0,
            duration_ms=12,
            test_results=[
                {
                    "nodeid": "tests/test_session.py::test_run",
                    "status": "passed",
                    "duration_ms": 12,
                }
            ],
        )
        await session.close()

        assert result["teardown_required"] is True
        assert session.completed
        assert observed == [(f"/v2/attempts/{assignment.attempt_id}/complete", 2)]
        with pytest.raises(LeaseUnavailable):
            await session.heartbeat()

    asyncio.run(scenario())


def test_locally_expired_lease_never_sends_an_operation():
    async def scenario():
        assignment = assigned(expires_in=-1)
        client = client_for(assignment)
        calls = 0

        async def request(path, body, key=None):
            nonlocal calls
            calls += 1
            return ok_response()

        client.request = request  # type: ignore[method-assign]
        session = LeaseSession(client, assignment)
        with pytest.raises(LeaseLost):
            await session.record_progress(IMAGE)
        assert calls == 0

    asyncio.run(scenario())
