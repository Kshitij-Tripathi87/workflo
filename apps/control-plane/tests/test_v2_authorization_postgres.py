"""Exercise real OAuth issuance and /v2 guards under forced PostgreSQL RLS."""

import asyncio
import os
from datetime import timedelta
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core import crypto, envelope
from app.core.config import settings
from app.db import database
from app.db.models import OAuthToken, TestRun as Run, User
from app.main import create_app
from app.services.native_oauth import OPERATOR_SCOPE


POSTGRES_URL = os.environ.get("WORKFLO_TEST_POSTGRES_URL", "")
pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not POSTGRES_URL, reason="requires a bootstrapped PostgreSQL runtime database"),
]

CLIENT = "workflo_cli"
GRANT = "urn:ietf:params:oauth:grant-type:device_code"
RUN_SCOPES = "workflo:projects:read workflo:runs:create workflo:runs:read workflo:receipts:read"


@pytest_asyncio.fixture
async def postgres_api(monkeypatch, strict_admission_authority):
    engine = create_async_engine(POSTGRES_URL, pool_size=2, max_overflow=0, hide_parameters=True)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "async_session_factory", sessions)
    monkeypatch.setattr(settings, "rls_enabled", True)
    monkeypatch.setattr(settings, "master_kek_hex", "a" * 64)
    monkeypatch.setattr(settings, "kek_provider", "static")
    envelope.reset_provider()
    try:
        actual = await database.verify_production_database()
        assert actual["runtime_role"] == "workflo_runtime"
        app = create_app(strict_admission_authority=strict_admission_authority)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://m1.test") as client:
            yield client, sessions
    finally:
        envelope.reset_provider()
        await engine.dispose()


@pytest.fixture
def strict_admission_authority():
    return None


async def browser_login(client):
    form = {"email": f"{uuid4().hex}@example.test", "password": "Fixture-only-password-42!"}
    signup = await client.post("/v1/auth/signup", data=form)
    assert signup.status_code == 200
    login = await client.post("/v1/auth/login", data=form)
    assert login.status_code == 200
    return signup.json(), login.json()


async def request_device(client, scopes):
    data = {"client_id": CLIENT}
    if scopes is not None:
        data["scope"] = scopes
    device = await client.post("/oauth/device/authorize", data=data)
    assert device.status_code == 200
    return device.json()


async def poll(client, device):
    return await client.post("/oauth/token", data={
        "grant_type": GRANT, "device_code": device["device_code"], "client_id": CLIENT,
    })


async def approve(client, browser, device, action="allow"):
    return await client.post("/device", data={
        "user_code": device["user_code"], "action": action, "access_token": browser["access_token"],
    })


async def native_login(client, browser, scopes=RUN_SCOPES):
    device = await request_device(client, scopes)
    consent = await approve(client, browser, device)
    assert "Authorization successful" in consent.text
    token = await poll(client, device)
    assert token.status_code == 200
    return token.json()


def bearer(token):
    return {"Authorization": "Bearer " + token["access_token"]}


async def refresh(client, token, *, path="/oauth/token"):
    return await client.post(path, data={
        "grant_type": "refresh_token", "client_id": CLIENT, "refresh_token": token["refresh_token"],
    })


async def test_m1_issuer_expiry_and_revocation_with_v1_compatibility(postgres_api):
    client, sessions = postgres_api
    account, browser = await browser_login(client)
    native = await native_login(client, browser, scopes=None)
    claims = crypto.verify_access_token(native["access_token"])
    assert native["expires_in"] == claims["exp"] - claims["iat"] == 900
    assert claims["aud"] == "workflo-v2"
    assert claims["jti"] != crypto.verify_access_token(browser["access_token"])["jti"]
    assert (await client.get("/v2/me", headers=bearer(native))).json()["user_id"] == account["user_id"]
    assert (await client.get("/v2/me", headers=bearer(browser))).status_code == 401
    assert (await client.get("/v2/me", headers={"X-API-Key": account["api_key"]})).status_code == 401
    assert (await client.get("/v1/runs", headers={"X-API-Key": account["api_key"]})).status_code == 200

    async with sessions() as db:
        record = await db.get(OAuthToken, claims["jti"])
        record.access_token_expires_at = crypto.utc_now() - timedelta(seconds=1)
        await db.commit()
    expired = await client.get("/v2/me", headers=bearer(native))
    assert expired.status_code == 401
    assert expired.json()["error"]["code"] == "UNAUTHENTICATED"
    assert expired.headers["WWW-Authenticate"] == "Bearer"

    rotated = await refresh(client, native, path="/v1/auth/token/refresh")
    assert rotated.status_code == 200
    replacement = rotated.json()
    assert (await client.get("/v2/me", headers=bearer(replacement))).status_code == 200
    revoked = await client.post("/v1/auth/token/revoke", data={
        "client_id": CLIENT, "token": replacement["refresh_token"], "token_type_hint": "refresh_token",
    })
    assert revoked.status_code == 200 and revoked.json()["revoked"] is True
    assert (await client.get("/v2/me", headers=bearer(replacement))).status_code == 401
    assert "Authorization successful" in (await approve(client, browser, await request_device(client, RUN_SCOPES))).text


async def test_m1_scope_and_project_isolation_with_forced_rls(postgres_api):
    client, sessions = postgres_api
    owners = [await browser_login(client), await browser_login(client)]
    (account_a, browser_a), (account_b, browser_b) = owners
    project_a, project_b = account_a["project_id"], account_b["project_id"]
    token_a = await native_login(client, browser_a)
    token_b = await native_login(client, browser_b)
    limited = await native_login(client, browser_a, "workflo:runs:read")
    identity_only = await native_login(client, browser_a, "openid")

    runs = []
    for project in (project_a, project_b):
        async with sessions.begin() as db:
            await database.set_tenant_context(db, project)
            run = Run(project_id=project, goal="synthetic-m1")
            db.add(run)
            await db.flush()
            runs.append(run.id)
    own, foreign = runs

    user_routes = (
        ("GET", "/me"), ("GET", "/projects"), ("POST", "/runs"),
        ("GET", f"/runs/{own}"), ("POST", f"/runs/{own}/cancel"),
        ("GET", f"/runs/{own}/receipt"), ("GET", f"/runs/{own}/evidence"),
        ("POST", "/runner-enrollments"), ("GET", "/runner-enrollments"),
        ("DELETE", "/runner-enrollments/unknown"), ("POST", "/runners/unknown/revoke"),
    )
    for method, path in user_routes:
        denied = await client.request(method, f"/v2{path}", headers=bearer(identity_only))
        assert denied.status_code == 403
        assert denied.json()["error"]["code"] == "FORBIDDEN"

    first = await client.get("/v2/projects", headers=bearer(token_a))
    second = await client.get("/v2/projects", headers=bearer(token_b))
    assert [item["project_id"] for item in first.json()["items"]] == [project_a]
    assert [item["project_id"] for item in second.json()["items"]] == [project_b]
    for method, suffix in (("GET", ""), ("POST", "/cancel"), ("GET", "/receipt"), ("GET", "/evidence")):
        other = await client.request(method, f"/v2/runs/{foreign}{suffix}", headers=bearer(token_a))
        missing = await client.request(method, f"/v2/runs/nonexistent{suffix}", headers=bearer(token_a))
        allowed = await client.request(method, f"/v2/runs/{own}{suffix}", headers=bearer(token_a))
        assert other.status_code == missing.status_code == 404
        assert other.json()["error"]["code"] == missing.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
        assert allowed.status_code == 404  # An owned legacy run is outside the M1 run store.
    assert (await client.get(f"/v2/runs/{own}/evidence", headers=bearer(limited))).status_code == 403
    assert (await client.post(f"/v2/runs/{foreign}/cancel", headers=bearer(limited))).status_code == 403
    assert (await client.post("/v2/runs", headers=bearer(token_a), json={"project_id": project_b})).status_code == 404
    assert (await client.post("/v2/runs", headers=bearer(token_a), json={"project_id": project_a})).status_code == 428

    claims = crypto.verify_access_token(token_a["access_token"])
    async with sessions.begin() as db:
        token = await db.get(OAuthToken, claims["jti"])
        token.scopes = [scope for scope in token.scopes if scope != "workflo:receipts:read"]
    assert (await client.get(f"/v2/runs/{own}/receipt", headers=bearer(token_a))).status_code == 403

    async with sessions.kw["bind"].connect() as connection:
        async with connection.begin():
            await connection.execute(text("SELECT set_config('app.current_project_id', :project, true)"), {"project": project_a})
            assert await connection.scalar(select(Run.id).where(Run.id == foreign)) is None
        # Reuse an explicitly pinned connection across transactions.
        async with connection.begin():
            assert not await connection.scalar(select(Run.id).limit(1))
            assert not await connection.scalar(text("SELECT current_setting('app.current_project_id', true)"))


async def test_m1_operator_requires_explicit_consent_and_current_owner(postgres_api):
    client, sessions = postgres_api
    account, browser = await browser_login(client)
    other, _ = await browser_login(client)
    ordinary = await native_login(client, browser, scopes=None)
    assert OPERATOR_SCOPE not in ordinary["scope"].split()
    assert (await client.get("/v2/runner-enrollments", headers=bearer(ordinary))).status_code == 403
    assert (await client.get("/v2/runner-enrollments", headers={"X-API-Key": account["api_key"]})).status_code == 401

    device = await request_device(client, OPERATOR_SCOPE)
    page = await client.get(device["verification_uri_complete"])
    assert OPERATOR_SCOPE in page.text and "Allow runner management" in page.text
    assert "Approval required" in (await approve(client, browser, device)).text
    assert (await poll(client, device)).json()["error"] == "authorization_pending"
    assert "Approval required" in (await approve(client, ordinary, device, "allow_operator")).text
    assert "Authorization successful" in (await approve(client, browser, device, "allow_operator")).text
    operator = (await poll(client, device)).json()
    assert (await client.get("/v2/runner-enrollments", headers=bearer(operator))).status_code == 503
    response = await client.post("/v2/runner-enrollments", headers=bearer(operator), json={"project_id": other["project_id"]})
    assert response.status_code == 404

    async with sessions.begin() as db:
        identity = await db.get(User, other["user_id"])
        identity.project_id = account["project_id"]
    assert (await client.get("/v2/runner-enrollments", headers=bearer(operator))).status_code == 403
    assert (await client.delete("/v2/runner-enrollments/foreign", headers=bearer(operator))).status_code == 403
    assert (await client.post("/v2/runners/foreign/revoke", headers=bearer(operator))).status_code == 403


async def test_m1_refresh_is_atomic_and_replay_revokes_family(postgres_api):
    client, sessions = postgres_api
    _, browser = await browser_login(client)
    token = await native_login(client, browser)
    initial_id = crypto.verify_access_token(token["access_token"])["jti"]
    responses = await asyncio.gather(refresh(client, token), refresh(client, token))
    assert sorted(response.status_code for response in responses) == [200, 400]
    replacement = next(response.json() for response in responses if response.status_code == 200)
    replacement_id = crypto.verify_access_token(replacement["access_token"])["jti"]
    assert (await client.get("/v2/me", headers=bearer(token))).status_code == 401
    assert (await client.get("/v2/me", headers=bearer(replacement))).status_code == 401
    assert (await refresh(client, replacement)).status_code == 400
    async with sessions() as db:
        initial = await db.get(OAuthToken, initial_id)
        rotated = await db.get(OAuthToken, replacement_id)
        assert initial.refresh_token_expires_at == rotated.refresh_token_expires_at
        assert initial.revoked_at is not None and rotated.revoked_at is not None
