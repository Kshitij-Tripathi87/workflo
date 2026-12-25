"""Real PostgreSQL, simulated enrolled runner and loopback model fixture."""
import pytest

from app.core.config import settings
from app.db import database
from app.services.api_key_service import ApiKeyService
from test_inference_gateway import FakeUpstreamHandler, _valid_request, fake_upstream
from test_runner_control import postgres_api, pytestmark, workspace


@pytest.fixture
async def project_key(workspace):
    # Each test uses its own ephemeral KEK. Do not leave ciphertext behind
    # for other tests authenticating against this shared disposable database.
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
