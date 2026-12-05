"""Trusted admission, signed claims, and lease fencing on PostgreSQL."""

import asyncio
from base64 import b64decode, b64encode, urlsafe_b64decode, urlsafe_b64encode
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
from app.db.models import M1RunnerLease, M1RunnerNonce, M1WorkerProgress
from app.main import create_app
from app.services.m1_runner_claims import ASSIGNMENT_CONTEXT, CLAIM_AUDIENCE, CLAIM_PATH
from app.services.m1_trust import GitHubCommitVerifier, M1Trust, hash_bytes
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


async def runner_update(client, runner, key, path, payload, **overrides):
    body = canonical_bytes(payload)
    headers = signed_claim(runner, key, **{"path": path, "body_digest": hash_bytes(body), **overrides})
    return await client.post(path, headers=headers, content=body)


async def test_heartbeat_completion_fencing_and_report_replay(postgres_api, tmp_path):
    base, sessions = postgres_api
    path, signer_path, _, _, accounts = await configure(base, tmp_path, tenants=2)
    (account, token, payload, runner, key), (_, _, _, other_runner, other_key) = accounts
    trust = M1Trust(str(path), str(signer_path), mock_github({"calls": 0}))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(m1_trust=trust)), base_url="http://m1.test") as client:
        assert (await client.post(CLAIM_PATH, headers=signed_claim(runner, key))).status_code == 204
        admitted = (await client.post("/v2/runs", headers=keyed(token), json=payload)).json()
        claimed = await client.post(CLAIM_PATH, headers=signed_claim(runner, key))
        assert claimed.status_code == 200
        lease = claimed.json()["lease"]
        attempt = admitted["attempt_id"]
        heartbeat = f"/v2/attempts/{attempt}/heartbeat"
        complete = f"/v2/attempts/{attempt}/complete"
        first = {"fencing_token": lease["fencing_token"], "sequence": 1}
        altered = await runner_update(client, runner, key, heartbeat, first, body_digest="sha256:" + "0" * 64)
        assert altered.status_code == 401
        foreign = await runner_update(client, other_runner, other_key, heartbeat, first)
        assert foreign.status_code == 404
        wrong_fence = await runner_update(client, runner, key, heartbeat, {**first, "fencing_token": 999})
        assert wrong_fence.status_code == 409 and wrong_fence.json()["error"]["code"] == "LEASE_EXPIRED"
        premature = await runner_update(client, runner, key, complete, {**first, "result": {"status": "blocked"}})
        assert premature.status_code == 409
        renewed = await runner_update(client, runner, key, heartbeat, first)
        assert renewed.status_code == 200 and renewed.json()["lease_expires_at"] >= lease["lease_expires_at"]
        repeated = await runner_update(client, runner, key, heartbeat, first)
        assert repeated.status_code == 409 and repeated.json()["error"]["code"] == "SEQUENCE_INVALID"

        report = {**first, "sequence": 2, "result": {"status": "blocked"}}
        accepted = await runner_update(client, runner, key, complete, report)
        assert accepted.status_code == 200 and accepted.json()["completion_status"] == "recorded"
        assert (await runner_update(client, runner, key, complete, report)).json() == accepted.json()
        conflicting = await runner_update(client, runner, key, complete, {**report, "result": {"status": "execution_failed"}})
        assert conflicting.status_code == 409
        assert (await runner_update(client, runner, key, heartbeat, {**first, "sequence": 3})).status_code == 409
        status = (await client.get(f"/v2/runs/{admitted['run_id']}", headers=bearer(token))).json()
        assert status["worker_completion_status"] == "recorded"
        assert status["state"] == "INFRASTRUCTURE_FAILED" and status["receipt_available"] is False
        assert (await client.post(CLAIM_PATH, headers=signed_claim(runner, key))).status_code == 204

    async with sessions.begin() as db:
        await set_tenant_context(db, account["project_id"])
        stored = await db.get(M1WorkerProgress, attempt)
        assert stored.sequence == 2 and stored.completion_json["status"] == "blocked"


async def test_expired_lease_cannot_heartbeat_or_post_completion(postgres_api, tmp_path):
    base, sessions = postgres_api
    path, signer_path, _, _, accounts = await configure(base, tmp_path)
    account, token, payload, runner, key = accounts[0]
    trust = M1Trust(str(path), str(signer_path), mock_github({"calls": 0}))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(m1_trust=trust)), base_url="http://m1.test") as client:
        assert (await client.post(CLAIM_PATH, headers=signed_claim(runner, key))).status_code == 204
        admitted = (await client.post("/v2/runs", headers=keyed(token), json=payload)).json()
        claimed = (await client.post(CLAIM_PATH, headers=signed_claim(runner, key))).json()
        attempt = admitted["attempt_id"]
        beat = {"fencing_token": claimed["lease"]["fencing_token"], "sequence": 1}
        assert (await runner_update(client, runner, key, f"/v2/attempts/{attempt}/heartbeat", beat)).status_code == 200
        async with sessions.begin() as db:
            await set_tenant_context(db, account["project_id"])
            (await db.get(M1RunnerLease, attempt)).expires_at = utc_now() - timedelta(seconds=1)
        for action, body in (("heartbeat", beat), ("complete", {**beat, "result": {"status": "blocked"}})):
            refused = await runner_update(client, runner, key, f"/v2/attempts/{attempt}/{action}", {**body, "sequence": 2})
            assert refused.status_code == 409
            assert refused.json()["error"]["code"] == "LEASE_EXPIRED"


async def test_worker_client_consumes_a_signed_claim_and_submits_evidence(postgres_api, tmp_path, monkeypatch):
    from workflo_schema.contracts.common import utc_now_ms
    from workflo_schema.contracts.m1_lease import WorkerCompletion
    from workflo_schema.contracts.receipt import ReceiptV5Payload, TeardownCheckId, TeardownVerificationV1, encode_dsse_payload
    from app.services.m1_publications import MEDIA_TYPE
    from workflo_worker_host.m1_runner import M1RunnerClient, M1Worker

    base, _ = postgres_api
    path, signer_path, registry, signer, accounts = await configure(base, tmp_path, tenants=2)
    (account, token, payload, runner, key), (_, foreign_token, _, _, _) = accounts
    trust = M1Trust(str(path), str(signer_path), mock_github({"calls": 0}))
    transport = httpx.ASGITransport(app=create_app(m1_trust=trust))
    ran = []

    def fixture_workload(claim, should_stop):
        assert not should_stop()
        assert claim.assignment.source.commit == COMMIT
        ran.append(claim.assignment)
        teardown = TeardownVerificationV1.model_validate({
            "verification_id": "fixture-teardown", "outcome": "verified_clean", "observed_at": utc_now_ms(),
            "verifier": {"component": "host_worker", "instance_id": "fixture-host", "version": "1"},
            "checks": [{"check_id": check.value, "passed": True, "detail": "fixture-private-diagnostic"}
                       for check in TeardownCheckId],
        })
        return WorkerCompletion(status="reported", qa_verdict="pass", evidence_digest="sha256:" + "b" * 64,
                                teardown=teardown)

    agent = M1RunnerClient("https://m1.test", runner, key, transport=transport)
    worker = M1Worker(agent, project_id=account["project_id"],
                      assignment_keys={hash_bytes(signer.public_key().public_bytes_raw()): signer.public_key()},
                      execute=fixture_workload)
    try:
        assert await worker.run_once() is None
        async with httpx.AsyncClient(transport=transport, base_url="https://m1.test") as client:
            admitted = await client.post("/v2/runs", headers=keyed(token), json=payload)
            assert admitted.status_code == 201
            run_path = f"/v2/runs/{admitted.json()['run_id']}"
            assert (await client.get(f"{run_path}/evidence", headers=bearer(token))).status_code == 404
            result = await worker.run_once()
            assert result == {"attempt_id": admitted.json()["attempt_id"], "completion_status": "recorded"}
            assert [item.attempt_id for item in ran] == [admitted.json()["attempt_id"]]
            status = (await client.get(run_path, headers=bearer(token))).json()
            assert status["worker_completion_status"] == "recorded"
            assert status["outcome"] is None and status["receipt_available"] is False
            evidence = await client.get(f"{run_path}/evidence", headers=bearer(token))
            assert evidence.status_code == 200 and evidence.headers["cache-control"] == "no-store"
            assert evidence.json()["worker_observation"]["classification"] == "worker_reported"
            assert evidence.json()["manifest_digest"] == "sha256:" + "b" * 64
            assert "fixture-private-diagnostic" not in evidence.text
            assert (await client.get(f"{run_path}/evidence", headers=bearer(foreign_token))).status_code == 404
            assert (await client.get(f"{run_path}/receipt", headers=bearer(token))).status_code == 404

            publication_key = Ed25519PrivateKey.generate()
            public = publication_key.public_key()
            public_path = tmp_path / "receipt-public.pem"
            public_path.write_bytes(public.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
            monkeypatch.setattr(settings, "m1_receipt_publication_dir", str(tmp_path))
            monkeypatch.setattr(settings, "m1_receipt_public_key_path", str(public_path))
            assignment = ran[0]
            now = utc_now_ms()
            fingerprint = hash_bytes(public.public_bytes_raw())
            digest = "sha256:" + "a" * 64
            receipt = ReceiptV5Payload.model_validate({
                "receipt_id": "fixture-receipt", "organization_id": registry["projects"][account["project_id"]]["policy_bundle"]["organization_id"],
                "project_id": assignment.project_id, "run_id": assignment.run_id, "attempt_id": assignment.attempt_id,
                "sandbox_id": assignment.sandbox_id,
                "source": {"provider": "github", "url": assignment.source.clone_url, "ref": COMMIT, "commit": COMMIT, "snapshot_digest": digest},
                "runtime": {"runtime_type": "microvm", "runtime_image_digest": assignment.image_digest,
                            "guest_kernel_digest": digest, "guest_rootfs_digest": digest},
                "execution_policy_digest": assignment.policy_digest, "execution_started_at": now, "execution_completed_at": now,
                "outcome": {"execution_status": "completed", "qa_verdict": "pass", "trust_status": "verified_clean",
                            "evidence_validation": "verified", "teardown_verification": "verified", "receipt_status": "verified"},
                "finding_summary_digest": digest, "evidence_manifest_digest": digest, "evidence_ledger_root": digest,
                "evidence_chain_version": 2, "limitations": ["synthetic receipt delivery fixture"], "issued_at": now,
                "teardown_verification": {"verification_id": "fixture-independent-teardown", "outcome": "verified_clean", "observed_at": now,
                    "verifier": {"component": "host_worker", "instance_id": "fixture-verifier", "version": "1"},
                    "checks": [{"check_id": check.value, "passed": True} for check in TeardownCheckId]},
                "signer_identity": {"signer_id": "fixture-publisher", "key_id": fingerprint, "provider": "kms", "public_key_fingerprint": fingerprint},
            })

            def sign(payload, issuer=publication_key):
                encoded = encode_dsse_payload(payload)
                raw = b64decode(encoded)
                kind = MEDIA_TYPE.encode("ascii")
                message = b"DSSEv1 %d %s %d %s" % (len(kind), kind, len(raw), raw)
                signature = issuer.sign(message)
                return json.dumps({"payload_type": MEDIA_TYPE, "payload": encoded, "signatures": [
                    {"keyid": payload.signer_identity.key_id, "sig": b64encode(signature).decode("ascii")},
                ]}, indent=2).encode("utf-8")

            file = tmp_path / f"{assignment.run_id}.json"
            published = sign(receipt)
            file.write_bytes(published)
            downloaded = await client.get(f"{run_path}/receipt", headers=bearer(token))
            assert downloaded.status_code == 200 and downloaded.content == published
            assert downloaded.headers["content-type"] == MEDIA_TYPE
            assert (await client.get(f"{run_path}/receipt", headers=bearer(foreign_token))).status_code == 404
            assert (await client.get(run_path, headers=bearer(token))).json()["receipt_available"] is True
            file.write_bytes(sign(receipt.model_copy(update={"execution_policy_digest": "sha256:" + "f" * 64})))
            assert (await client.get(f"{run_path}/receipt", headers=bearer(token))).status_code == 503
            tampered = json.loads(published)
            tampered["signatures"][0]["sig"] = b64encode(bytes(64)).decode("ascii")
            file.write_text(json.dumps(tampered), encoding="utf-8")
            assert (await client.get(f"{run_path}/receipt", headers=bearer(token))).status_code == 503
            assert (await client.get(run_path, headers=bearer(token))).json()["receipt_available"] is False
            assignment_public = signer.public_key()
            assignment_fingerprint = hash_bytes(assignment_public.public_bytes_raw())
            public_path.write_bytes(assignment_public.public_bytes(
                serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
            ))
            wrong_signer = receipt.signer_identity.model_copy(update={
                "key_id": assignment_fingerprint, "public_key_fingerprint": assignment_fingerprint,
            })
            file.write_bytes(sign(receipt.model_copy(update={"signer_identity": wrong_signer}), signer))
            assert (await client.get(f"{run_path}/receipt", headers=bearer(token))).status_code == 503
    finally:
        await agent.aclose()
