"""Trusted admission, signed claims, and lease fencing on PostgreSQL."""

import asyncio
from base64 import urlsafe_b64decode, urlsafe_b64encode
from datetime import datetime, timedelta, timezone
import json
from uuid import uuid4

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import select

from app.core.config import settings
from app.core.crypto import utc_now
from app.db.database import set_tenant_context
from app.db.models import M1RunnerLease, M1RunnerNonce
from app.main import create_app
from app.services.m1_runner_claims import ASSIGNMENT_CONTEXT, CLAIM_AUDIENCE, CLAIM_PATH
from app.services.m1_trust import GitHubCommitVerifier, M1Trust
from test_m1_admission_postgres import COMMIT, REPOSITORY, FixtureAuthority, keyed
from test_v2_authorization_postgres import POSTGRES_URL, bearer, browser_login, native_login, postgres_api, strict_admission_authority
from workflo_schema.contracts import ExecutionPolicyBundleV1
from workflo_schema.contracts.canonical import canonical_bytes


pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not POSTGRES_URL, reason="requires PostgreSQL runtime database")]


def b64(data: bytes) -> str:
    return urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def signed_claim(runner_id, key, **overrides):
    now = int(datetime.now(timezone.utc).timestamp())
    header = b64(b'{"alg":"EdDSA","typ":"workflo-runner+jwt"}')
    claims = {"sub": runner_id, "aud": CLAIM_AUDIENCE, "jti": uuid4().hex,
              "iat": now, "exp": now + 60, "method": "POST", "path": CLAIM_PATH, **overrides}
    message = f"{header}.{b64(json.dumps(claims).encode())}"
    return {"Authorization": f"Runner {message}.{b64(key.sign(message.encode()))}"}


def mock_github(github_response):
    def send(request):
        assert request.method == "GET"
        assert str(request.url) == f"https://api.github.com/repos/{REPOSITORY}/commits/{COMMIT}"
        assert request.headers["Accept"] == "application/vnd.github.sha"
        github_response["calls"] += 1
        return httpx.Response(github_response.get("status", 200), content=github_response.get("body", COMMIT))

    return GitHubCommitVerifier(transport=httpx.MockTransport(send))


async def configure(base, tmp_path, *, tenants=1):
    authority = FixtureAuthority()
    config = {"projects": {}, "runners": {}}
    accounts = []
    for _ in range(tenants):
        account, browser = await browser_login(base)
        token = await native_login(base, browser)
        payload = authority.prepare(account)
        project_id = account["project_id"]
        approval = authority.approvals[account["user_id"], project_id]
        key = Ed25519PrivateKey.generate()
        config["projects"][project_id] = {
            "repositories": [REPOSITORY], "profile": payload["profile"],
            "policy_bundle": approval.policy_bundle.model_dump(mode="json"),
            "image_digest": approval.image_digest, "max_pending_runs": 2,
        }
        config["runners"][approval.runner_id] = {
            "project_id": project_id, "pool_id": "fixture-pool",
            "public_key_hex": key.public_key().public_bytes_raw().hex(),
            "image_digest": approval.image_digest, "capacity": payload["resources"],
            "verified_until": (datetime.now(timezone.utc) + timedelta(minutes=20)).isoformat(),
        }
        accounts.append((account, token, payload, approval.runner_id, key))
    signer = Ed25519PrivateKey.generate()
    config_path = tmp_path / "m1-trust.json"
    secret_path = tmp_path / "m1-assignment.pem"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    secret_path.write_bytes(signer.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    return config_path, secret_path, config, signer, accounts


async def test_runner_presence_admission_and_exclusive_signed_claim(postgres_api, tmp_path):
    base, sessions = postgres_api
    config_path, signer_path, _, signer, accounts = await configure(base, tmp_path, tenants=2)
    (a, user_a, payload_a, runner_a, key_a), (b, user_b, payload_b, runner_b, key_b) = accounts
    github = {"calls": 0}
    trust = M1Trust(str(config_path), str(signer_path), mock_github(github))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(m1_trust=trust)), base_url="http://m1.test") as client:
        stale = await client.post("/v2/runs", headers=keyed(user_a), json=payload_a)
        assert stale.status_code == 422 and stale.json()["error"]["code"] == "RUNNER_INELIGIBLE"
        for runner, key in ((runner_a, key_a), (runner_b, key_b)):
            assert (await client.post(CLAIM_PATH, headers=signed_claim(runner, key))).status_code == 204

        cross = {**payload_a, "runner_selector": {"runner_id": runner_b}}
        assert (await client.post("/v2/runs", headers=keyed(user_a, "foreign-runner"), json=cross)).status_code == 422
        admitted = await client.post("/v2/runs", headers=keyed(user_a), json=payload_a)
        assert admitted.status_code == 201
        other = await client.post(CLAIM_PATH, headers=signed_claim(runner_b, key_b))
        assert other.status_code == 204
        assert (await client.get(f"/v2/runs/{admitted.json()['run_id']}", headers=bearer(user_b))).status_code == 404

        header = signed_claim(runner_a, key_a)
        replies = await asyncio.gather(
            client.post(CLAIM_PATH, headers=header),
            client.post(CLAIM_PATH, headers=signed_claim(runner_a, key_a)),
        )
        assert sorted(reply.status_code for reply in replies) == [200, 204]
        result = next(reply.json() for reply in replies if reply.status_code == 200)
        body = result["assignment"]
        assert body["run_id"] == admitted.json()["run_id"]
        assert body["attempt_id"] == admitted.json()["attempt_id"]
        assert body["project_id"] == a["project_id"] and body["runner_id"] == runner_a
        assert body["source"]["commit"] == COMMIT and body["lease"] == result["lease"]
        assert ExecutionPolicyBundleV1.model_validate(body["policy_bundle"]).digest() == body["policy_digest"]
        encoded = result["signature"]["value"]
        signer.public_key().verify(urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)), ASSIGNMENT_CONTEXT + canonical_bytes(body))
        repeated = await client.post(CLAIM_PATH, headers=header)
        assert repeated.status_code == 401

        queued = await client.post("/v2/runs", headers=keyed(user_a, "wait-in-queue"), json=payload_a)
        assert queued.status_code == 201
        # The runner has one unresolved lease, and cannot consume the second attempt.
        assert (await client.post(CLAIM_PATH, headers=signed_claim(runner_a, key_a))).status_code == 204
        busy = await client.post("/v2/runs", headers=keyed(user_a, "at-quota"), json={**payload_a, "queue_if_busy": False})
        assert busy.status_code == 429 and busy.json()["error"]["code"] == "QUOTA_EXCEEDED"
        assert github["calls"] >= 3

    async with sessions.begin() as db:
        await set_tenant_context(db, b["project_id"])
        assert not await db.scalar(select(M1RunnerLease.attempt_id))
        await set_tenant_context(db, a["project_id"])
        lease = (await db.scalars(select(M1RunnerLease))).one()
        assert lease.attempt_id == admitted.json()["attempt_id"] and lease.fencing_token == 1
        assert len((await db.scalars(select(M1RunnerNonce))).all()) == 4


async def test_runner_key_revocation_and_source_verification(postgres_api, tmp_path, monkeypatch):
    base, _ = postgres_api
    config_path, signer_path, config, _, accounts = await configure(base, tmp_path)
    account, token, payload, runner_id, key = accounts[0]
    monkeypatch.setattr(settings, "m1_trust_config_path", str(config_path))
    monkeypatch.setattr(settings, "m1_assignment_key_path", str(signer_path))
    # The default app wires its real service from operator settings.
    app = create_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://m1.test") as client:
        assert (await client.post(CLAIM_PATH, headers=bearer(token))).status_code == 401
        assert (await client.post(CLAIM_PATH, headers={"X-API-Key": account["api_key"]})).status_code == 401
        assert (await client.post(CLAIM_PATH, headers=signed_claim(runner_id, Ed25519PrivateKey.generate()))).status_code == 401
        assert (await client.post(CLAIM_PATH, headers=signed_claim(runner_id, key, path="/v2/runner/other"))).status_code == 401
        assert (await client.post(CLAIM_PATH, headers=signed_claim(runner_id, key, exp=1))).status_code == 401
        assert (await client.post(CLAIM_PATH, headers=signed_claim(runner_id, key))).status_code == 204

    github = {"calls": 0, "body": "0" * 40}
    trust = M1Trust(str(config_path), str(signer_path), mock_github(github))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(m1_trust=trust)), base_url="http://m1.test") as client:
        forbidden = {**payload, "source": {**payload["source"], "repository": "example-org/foreign",
                                          "clone_url": "https://github.com/example-org/foreign"}}
        assert (await client.post("/v2/runs", headers=keyed(token, "foreign-source"), json=forbidden)).status_code == 403
        assert github["calls"] == 0
        assert (await client.post("/v2/runs", headers=keyed(token), json=payload)).status_code == 403
        github.update(status=302, body="")
        assert (await client.post("/v2/runs", headers=keyed(token), json=payload)).status_code == 503
        github.update(status=200, body=COMMIT)
        assert (await client.post("/v2/runs", headers=keyed(token), json=payload)).status_code == 201
        config["runners"].clear()
        config_path.write_text(json.dumps(config), encoding="utf-8")
        assert (await client.post(CLAIM_PATH, headers=signed_claim(runner_id, key))).status_code == 401


async def test_expired_lease_does_not_reassign_work(postgres_api, tmp_path):
    base, sessions = postgres_api
    path, signer_path, _, _, accounts = await configure(base, tmp_path)
    account, token, payload, runner, key = accounts[0]
    trust = M1Trust(str(path), str(signer_path), mock_github({"calls": 0}))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(m1_trust=trust)), base_url="http://m1.test") as client:
        assert (await client.post(CLAIM_PATH, headers=signed_claim(runner, key))).status_code == 204
        initial = await client.post("/v2/runs", headers=keyed(token), json=payload)
        assert initial.status_code == 201
        busy = await client.post("/v2/runs", headers=keyed(token, "no-wait"), json={**payload, "queue_if_busy": False})
        assert busy.status_code == 422
        assert (await client.post(CLAIM_PATH, headers=signed_claim(runner, key))).status_code == 200
        async with sessions.begin() as db:
            await set_tenant_context(db, account["project_id"])
            (await db.get(M1RunnerLease, initial.json()["attempt_id"])).expires_at = utc_now() - timedelta(seconds=1)
        assert (await client.post(CLAIM_PATH, headers=signed_claim(runner, key))).status_code == 204
        rejected = await client.post("/v2/runs", headers=keyed(token, "expired-lease"), json=payload)
        assert rejected.status_code == 422 and rejected.json()["error"]["code"] == "RUNNER_INELIGIBLE"
