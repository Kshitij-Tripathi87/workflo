"""Real ASGI requests and direct SQL with the same restricted PostgreSQL login."""

import asyncio
import os
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.v1.workspaces import context
from app.core.config import settings
from app.db import database
from app.main import create_app

url = os.getenv("WORKFLO_TEST_POSTGRES_URL")
pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not url, reason="PostgreSQL required"),
]


@pytest.fixture
async def api(monkeypatch):
    engine = create_async_engine(url, pool_size=3)
    monkeypatch.setattr(settings, "rls_enabled", True)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(
        database,
        "async_session_factory",
        async_sessionmaker(engine, expire_on_commit=False),
    )
    assert (await database.verify_production_database())[
        "runtime_role"
    ] == "workflo_runtime"
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app()), base_url="http://test"
        ) as client:
            yield client
    finally:
        await engine.dispose()


async def account(api):
    data = {"email": f"{uuid4()}@example.invalid", "password": str(uuid4())}
    signup = await api.post("/v1/auth/signup", data=data)
    assert signup.status_code == 200 and signup.json()["api_key"] is None
    login = await api.post("/v1/auth/login", data=data)
    assert login.status_code == 200
    return (
        signup.json(),
        {"Authorization": "Bearer " + login.json()["access_token"]},
        login.json(),
    )


async def test_rotation(api):
    _, original, pair = await account(api)
    data = {
        "grant_type": "refresh_token",
        "client_id": "workflo_cli",
        "refresh_token": pair["refresh_token"],
    }
    first = await api.post("/oauth/token", data=data)
    assert first.status_code == 200
    assert (await api.get("/v1/workspaces", headers=original)).status_code == 401
    headers = {"Authorization": "Bearer " + first.json()["access_token"]}
    assert (await api.get("/v1/workspaces", headers=headers)).status_code == 200
    assert (await api.post("/v1/auth/token/refresh", data=data)).status_code == 400
    assert (await api.get("/v1/workspaces", headers=headers)).status_code == 401


async def test_race_and_logout(api):
    _, _, pair = await account(api)
    data = {
        "grant_type": "refresh_token",
        "client_id": "workflo_cli",
        "refresh_token": pair["refresh_token"],
    }
    replies = await asyncio.gather(
        *(
            api.post(path, data=data)
            for path in ["/oauth/token", "/v1/auth/token/refresh"]
        )
    )
    assert sorted(r.status_code for r in replies) == [200, 400]
    successor = next(r.json() for r in replies if r.status_code == 200)
    assert (
        await api.get(
            "/v1/workspaces",
            headers={"Authorization": "Bearer " + successor["access_token"]},
        )
    ).status_code == 401
    _, headers, pair = await account(api)
    logout = await api.post(
        "/oauth/revoke",
        data={"token": pair["refresh_token"], "client_id": "workflo_cli"},
    )
    assert logout.status_code == 200
    assert (await api.get("/v1/workspaces", headers=headers)).status_code == 401


async def test_boundaries(api):
    a, owner, _ = await account(api)
    b, other, _ = await account(api)
    root = "/v1/workspaces/" + a["org_id"]
    assert (await api.get(root + "/projects", headers=other)).status_code == 404
    assert (
        await api.get("/v1/workspaces/" + b["org_id"] + "/members", headers=owner)
    ).status_code == 404
    assert (await api.get(root + "/members")).status_code == 401
    result = await api.post(
        root + "/projects", headers=owner, json={"name": "Accounting"}
    )
    assert result.status_code == 201
    project = result.json()["id"]
    async with database.async_session_factory() as db:
        await context(db, b["user_id"], b["org_id"])
        for table, col in [
            ("organizations", "id"),
            ("users", "id"),
            ("projects", "org_id"),
            ("organization_memberships", "org_id"),
            ("workspace_audit", "org_id"),
        ]:
            assert (
                await db.scalar(
                    text(f"SELECT count(*) FROM {table} WHERE {col}=:id"),
                    {"id": a["user_id" if table == "users" else "org_id"]},
                )
                == 0
            )
        assert await db.scalar(text("SELECT count(*) FROM projects")) == 1
        await db.commit()
        assert await db.scalar(text("SELECT count(*) FROM projects")) == 0
    for role in ("reviewer", "developer", "lead", "admin"):
        invitation = await api.post(
            root + "/invitations",
            headers=owner,
            json={"role": role, "user_id": b["user_id"]},
        )
        assert invitation.status_code == 201
        accept = "/v1/workspaces/invitations/" + invitation.json()["id"] + "/accept"
        assert (await api.post(accept, headers=owner)).status_code == 404
        assert (await api.post(accept, headers=other)).status_code == 200
        assert (await api.post(accept, headers=other)).status_code == 404
        assert len((await api.get("/v1/workspaces", headers=other)).json()) == 2
        admin = role == "admin"
        for page in ("members", "audit"):
            assert (await api.get(root + "/" + page, headers=other)).status_code == (
                200 if admin else 403
            )
        assert (
            await api.post(root + "/projects", headers=other, json={"name": "Project"})
        ).status_code == (201 if admin else 403)
        if not admin:
            assert (await api.get(root + "/projects", headers=other)).json() == []
            grant = root + "/projects/" + project + "/members/" + b["user_id"]
            assert (await api.put(grant, headers=other)).status_code == 403
            assert (await api.put(grant, headers=owner)).status_code == 204
            visible = (await api.get(root + "/projects", headers=other)).json()
            assert [p["id"] for p in visible] == [project]
            assert (await api.delete(grant, headers=owner)).status_code == 204
            assert (await api.get(root + "/projects", headers=other)).json() == []
        assert (
            await api.delete(root + "/members/" + a["user_id"], headers=other)
        ).status_code == 403
        assert (
            await api.delete(root + "/members/" + b["user_id"], headers=owner)
        ).status_code == 204
        assert (await api.get(root + "/projects", headers=other)).status_code == 404
    assert len((await api.get(root + "/audit", headers=owner)).json()) >= 13


async def test_device_race(api):
    _, _, pair = await account(api)
    dc = (
        await api.post(
            "/oauth/device/authorize",
            data={"client_id": "workflo_cli", "scope": "openid"},
        )
    ).json()
    await api.post(
        "/device",
        data={
            "action": "allow",
            "access_token": pair["access_token"],
            "user_code": dc["user_code"],
        },
    )
    data = {
        "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
        "device_code": dc["device_code"],
        "client_id": "workflo_cli",
    }
    replies = await asyncio.gather(
        *(
            api.post(path, data=data)
            for path in ["/oauth/token", "/v1/auth/device/token"]
        )
    )
    assert sorted(r.status_code for r in replies) == [200, 400]
    result = next(r.json() for r in replies if r.status_code == 200)
    assert (
        await api.get(
            "/v1/workspaces",
            headers={"Authorization": "Bearer " + result["access_token"]},
        )
    ).status_code == 403


async def test_cancel_invitation(api):
    a, owner, _ = await account(api)
    b, other, _ = await account(api)
    root = "/v1/workspaces/" + a["org_id"]
    invite = await api.post(
        root + "/invitations",
        headers=owner,
        json={"user_id": b["user_id"], "role": "lead"},
    )
    invitation = "/invitations/" + invite.json()["id"]
    assert (await api.delete(root + invitation, headers=owner)).status_code == 204
    assert (
        await api.post("/v1/workspaces" + invitation + "/accept", headers=other)
    ).status_code == 404


async def test_overlap(api, monkeypatch):
    import secrets

    from app.services.oauth_token_service import verify_key_overlap

    _, headers, pair = await account(api)
    old = settings.token_lookup_keys
    new = "2:" + secrets.token_hex(32)
    monkeypatch.setattr(settings, "token_lookup_keys", new + "," + old)
    assert (await api.get("/v1/workspaces", headers=headers)).status_code == 200
    result = await api.post(
        "/v1/auth/token/refresh",
        data={
            "grant_type": "refresh_token",
            "refresh_token": pair["refresh_token"],
            "client_id": "workflo_cli",
        },
    )
    assert result.status_code == 200
    async with database.async_session_factory() as db:
        await verify_key_overlap(db)
        monkeypatch.setattr(settings, "token_lookup_keys", new)
        with pytest.raises(RuntimeError, match="Missing lookup key"):
            await verify_key_overlap(db)


async def test_cross_tenant_writes(api):
    from sqlalchemy.exc import DBAPIError

    a, owner, _ = await account(api)
    b, _, _ = await account(api)
    path = f"/v1/workspaces/{a['org_id']}/projects/{b['project_id']}/members/{a['user_id']}"
    assert (await api.put(path, headers=owner)).status_code == 409
    async with database.async_session_factory() as db:
        await context(db, a["user_id"], a["org_id"])
        assert (
            await db.execute(
                text("DELETE FROM organization_memberships WHERE org_id=:org"),
                {"org": b["org_id"]},
            )
        ).rowcount == 0
        for sql, code in [
            (
                "INSERT INTO project_memberships VALUES(wf_org(), :pid, wf_actor())",
                "23503",
            ),
            (
                "INSERT INTO workspace_audit(org_id,actor,action,target) VALUES(:org,wf_actor(),'test','test')",
                "42501",
            ),
        ]:
            with pytest.raises(DBAPIError) as err:
                async with db.begin_nested():
                    await db.execute(
                        text(sql), {"org": b["org_id"], "pid": b["project_id"]}
                    )
            assert err.value.orig.sqlstate == code
