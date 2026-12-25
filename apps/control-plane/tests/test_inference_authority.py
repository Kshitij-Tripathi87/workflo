"""Real PostgreSQL, simulated enrolled runner and loopback model fixture."""
import pytest

from app.core.config import settings
from app.db import database
from app.services.api_key_service import ApiKeyService
from test_inference_gateway import FakeUpstreamHandler, _valid_request, fake_upstream
from test_runner_control import postgres_api, pytestmark, workspace


@pytest.fixture(autouse=True)
def shared_test_key(token_test_material, monkeypatch):
    # Same disposable DB as test_postgres_rls_integration. The lookup path
    # reads encrypted rows from that fixture on a second suite invocation.
    from app.core import envelope

    monkeypatch.setattr(settings, "master_kek_hex", "a" * 64)
    monkeypatch.setattr(settings, "kek_provider", "static")
    envelope.reset_provider()


@pytest.fixture
async def project_key(workspace):
    async with database.async_session_factory() as db:
        raw, record = await ApiKeyService(db).create_key(workspace.pid)
        try:
            yield raw
        finally:
            await database.set_tenant_context(db, workspace.pid)
            assert await ApiKeyService(db).revoke_key(record.id)


async def test_fenced_runner_plan(workspace, fake_upstream, monkeypatch, project_key):
    w = workspace
    runner, _ = await w.runner()
    (await w.submit()).raise_for_status()
    job = await runner.claim()
    monkeypatch.setattr(settings, "inference_require_runner", True)

    def signed(assignment=job):
        return runner.signed_plan(assignment, _valid_request(), project_key)

    original = database.set_api_key_lookup_mode

    async def scoped_only(db, *, enabled):
        assert not enabled, "signed requests must never enable global key lookup"
        await original(db, enabled=False)

    monkeypatch.setattr(database, "set_api_key_lookup_mode", scoped_only)
    invalid = signed()
    invalid.headers["X-Workflo-Key"] = "invalid"
    assert (await w.api.send(invalid)).status_code == 401
    unsigned = signed()
    del unsigned.headers["Authorization"]
    assert (await w.api.send(unsigned)).status_code == 401
    modified = signed()
    modified.headers["Idempotency-Key"] = "different"
    assert (await w.api.send(modified)).status_code == 401
    wrong = job.model_copy(update={"generation": 2})
    assert (await w.api.send(signed(wrong))).status_code == 409
    assert not FakeUpstreamHandler.calls
    request = signed()
    reply = await w.api.send(request)
    assert reply.status_code == 200, reply.text
    assert reply.json()["provenance"]["charged_tokens"] == 151
    assert (await w.api.send(request)).status_code == 401
    cancelled = await w.api.post(f"/v2/runs/{job.run_id}/cancel", params=w.query, headers=w.dev)
    cancelled.raise_for_status()
    assert (await w.api.send(signed())).status_code == 409
    assert len(FakeUpstreamHandler.calls) == 1


async def test_cancel_during_provider_charges_but_withholds_plan(
    workspace, fake_upstream, project_key, monkeypatch
):
    import asyncio
    import threading

    import httpx
    from app.api.v1 import inference
    from workflo_schema.inference import InferenceGatewayRequest
    from workflo_worker_host.control import LeaseSession

    w = workspace
    runner, _ = await w.runner()
    (await w.submit()).raise_for_status()
    job = await runner.claim()
    lease = LeaseSession(runner, job)
    body = InferenceGatewayRequest(**_valid_request(session_id=str(job.run_id)))
    monkeypatch.setattr(settings, "inference_require_runner", True)
    response = await lease.request_plan(body, api_key=project_key)
    assert response.provenance.charged_tokens == 151

    started = asyncio.Event()
    resume = threading.Event()
    loop = asyncio.get_running_loop()
    original = inference._call_upstream

    def delayed(messages):
        loop.call_soon_threadsafe(started.set)
        assert resume.wait(10)
        return original(messages)

    monkeypatch.setattr(inference, "_call_upstream", delayed)
    task = asyncio.create_task(lease.request_plan(body, api_key=project_key))
    try:
        await asyncio.wait_for(started.wait(), 5)
        cancelled = await w.api.post(
            f"/v2/runs/{job.run_id}/cancel", params=w.query, headers=w.dev
        )
        cancelled.raise_for_status()
    finally:
        resume.set()
    with pytest.raises(httpx.HTTPStatusError) as stale:
        await task
    assert stale.value.response.status_code == 409
    usage = await w.api.get("/v1/inference/usage", headers={"X-Workflo-Key": project_key})
    assert usage.json()["tokens_used"] == 302
    assert usage.json()["tokens_reserved"] == 0
