"""Exercise signed deployment admission and dispatch against forced PostgreSQL RLS."""
import asyncio
import json
import os
from datetime import timedelta
from pathlib import Path
from secrets import token_urlsafe

import pytest
from app.core.config import settings
from app.db.deployment import DeploymentAction, DeploymentDispatch
from app.services import deployment_assurance as service
from app.services.deployment_worker import claim, complete
from app.services.native_oauth import DEPLOYMENT_OPERATOR_SCOPE
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from sandbox_isolation.deployment_receipt import (
    DeploymentTrust,
    sign_packet,
    verify_packet,
)
from sqlalchemy import select
from test_v2_authorization_postgres import (
    POSTGRES_URL,
    RUN_SCOPES,
    approve,
    bearer,
    browser_login,
    native_login,
    poll,
    request_device,
)
from test_v2_authorization_postgres import (
    postgres_api as postgres_fixture,
)
from test_v2_authorization_postgres import (
    strict_admission_authority as admission_fixture,
)
from workflo_schema.contracts.assurance import (
    ACTION_PATH,
    HEARTBEAT_DOMAIN,
    HEARTBEAT_PATH,
    INTENT_DOMAIN,
    OBSERVATION_DOMAIN,
    OBSERVATION_PATH,
    QA_DOMAIN,
    QA_PATH,
    DeploymentContract,
    DeploymentEvidence,
    DeploymentIntent,
    DeploymentObservation,
    DeploymentTarget,
    Enrollment,
    ImageQAEvidence,
    ObserverHeartbeat,
    SignedDeploymentIntent,
    SignedDeploymentObservation,
    SignedImageQA,
    SignedObserverHeartbeat,
)
from workflo_schema.contracts.common import format_utc_ms

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not POSTGRES_URL, reason="requires forced PostgreSQL RLS")]
postgres_api = postgres_fixture
strict_admission_authority = admission_fixture


async def test_concurrent_admission_replay_and_project_isolation(postgres_api, monkeypatch, tmp_path):
    client, sessions = postgres_api
    account, browser = await browser_login(client)
    _, foreign_browser = await browser_login(client)
    project = account["project_id"]
    device = await request_device(client, RUN_SCOPES + " " + DEPLOYMENT_OPERATOR_SCOPE)
    assert "Approval required" in (await approve(client, browser, device)).text
    assert "Authorization successful" in (await approve(client, browser, device, "allow_operator")).text
    token = await poll(client, device)
    assert token.status_code == 200
    operator = bearer(token.json())
    foreign = bearer(await native_login(client, foreign_browser))
    agent = Ed25519PrivateKey.generate()
    observer = Ed25519PrivateKey.generate()
    producer = Ed25519PrivateKey.generate()
    stamp = service.now() - timedelta(seconds=1)
    expiry = format_utc_ms(stamp + timedelta(minutes=3))
    enrollment = Enrollment(identity_id="agent", role="agent", runtime="test", key_version=1,
                            public_key_hex=agent.public_key().public_bytes_raw().hex(),
                            created_at=format_utc_ms(stamp), expires_at=expiry, contract_ids=("demo",))
    target = DeploymentTarget(cluster="demo", namespace="demo", deployment="demo", container="app", uid="demo")
    image = "sha256:" + "a" * 64
    contract = DeploymentContract(contract_id="demo", version=1, target=target, image_repository="registry.test/demo",
                                  allowed_digests=(image,), observer_id="observer", require_qa_evidence=True,
                                  qa_producer_id="qa", qa_suite_digest="sha256:" + "b" * 64)
    root = "/v2/assurance"
    assert (await client.put(root + "/keys/agent/1", headers=operator, json=enrollment.model_dump(mode="json"))).status_code == 201
    observer_enrollment = enrollment.model_copy(update={
        "identity_id": "observer", "role": "observer",
        "public_key_hex": observer.public_key().public_bytes_raw().hex(),
    })
    assert (await client.put(root + "/keys/observer/1", headers=operator,
                             json=observer_enrollment.model_dump(mode="json"))).status_code == 201
    producer_enrollment = enrollment.model_copy(update={
        "identity_id": "qa", "role": "qa_producer",
        "public_key_hex": producer.public_key().public_bytes_raw().hex(),
    })
    assert (await client.put(root + "/keys/qa/1", headers=operator,
                             json=producer_enrollment.model_dump(mode="json"))).status_code == 201
    assert (await client.put(root + "/contracts/demo/1", headers=operator, json=contract.model_dump(mode="json"))).status_code == 201
    intent = DeploymentIntent(project_id=project, agent_id="agent", key_version=1, contract_id="demo",
                              contract_version=1, contract_digest=contract.digest(), target=target, image_digest=image,
                              issued_at=format_utc_ms(stamp), expires_at=expiry, nonce=token_urlsafe(32),
                              idempotency_key=token_urlsafe(32))

    def signed(value):
        return SignedDeploymentIntent(intent=value, signature=agent.sign(value.signing_bytes(INTENT_DOMAIN)).hex()).model_dump(mode="json")

    packet = signed(intent)
    forged = {**packet, "signature": "00" * 64}
    assert (await client.post(ACTION_PATH, json=forged)).status_code == 401
    for change in ({"image_digest": "sha256:" + "f" * 64}, {"target": target.model_copy(update={"uid": "foreign"})}):
        assert (await client.post(ACTION_PATH, json=signed(intent.model_copy(update=change)))).status_code == 403
    a, b = await asyncio.gather(client.post(ACTION_PATH, json=packet), client.post(ACTION_PATH, json=packet))
    assert sorted([a.status_code, b.status_code]) == [200, 201]
    action_id = a.json()["action_id"]
    assert b.json()["action_id"] == action_id
    heartbeat = ObserverHeartbeat(
        project_id=project, observer_id=contract.observer_id, key_version=1, contract_id=contract.contract_id,
        contract_version=contract.version, contract_digest=contract.digest(), target=target,
        issued_at=format_utc_ms(stamp), expires_at=expiry, nonce=token_urlsafe(32),
    )
    pulse = SignedObserverHeartbeat(
        heartbeat=heartbeat, signature=observer.sign(heartbeat.signing_bytes(HEARTBEAT_DOMAIN)).hex(),
    ).model_dump(mode="json")
    assert (await client.post(HEARTBEAT_PATH, json=pulse)).status_code == 204
    assert (await client.post(HEARTBEAT_PATH, json=pulse)).status_code == 409
    for change in ({"nonce": token_urlsafe(32)}, {"idempotency_key": token_urlsafe(32)}):
        assert (await client.post(ACTION_PATH, json=signed(intent.model_copy(update=change)))).status_code == 409
    assert (await client.get(f"{ACTION_PATH}/{action_id}", headers=foreign)).status_code == 404
    async with sessions() as db:
        assert await db.scalar(select(DeploymentAction)) is None
        await service.project_context(db, project)
        assert len((await db.scalars(select(DeploymentDispatch))).all()) == 1
    async with sessions() as db:
        assignment = await claim(db, project, target, "worker")
        assert assignment.capability.action_id == action_id
        assert not assignment.capability.inspect_only
    async with sessions() as db:
        assert await claim(db, project, target, "other") is None
    async with sessions() as db:
        await service.project_context(db, project)
        dispatch = await db.get(DeploymentDispatch, (project, action_id))
        dispatch.lease_end = service.now() - timedelta(seconds=1)
        await db.commit()
    async with sessions() as db:
        recovered = await claim(db, project, target, "other")
        assert recovered.capability.inspect_only
        assert recovered.generation == assignment.generation + 1
    async with sessions() as db:
        assert not await complete(db, assignment, "worker", "applied", "1")
    async with sessions() as db:
        assert await complete(db, recovered, "other", "unknown", None)
    result = await client.get(f"{ACTION_PATH}/{action_id}", headers=operator)
    assert result.json()["phase"] == "awaiting_observation"
    assert result.json()["decision"] is None
    assert result.json()["observer"]["state"] == "reachable"
    observation = DeploymentObservation(
        project_id=project, action_id=action_id, observer_id="observer", key_version=1,
        target=target, resource_version="7", observed_at=format_utc_ms(service.now()), nonce=token_urlsafe(32),
        image=f"{contract.image_repository}@{image}", rollout_ready=True,
    )
    body = SignedDeploymentObservation(
        observation=observation,
        signature=observer.sign(observation.signing_bytes(OBSERVATION_DOMAIN)).hex(),
    ).model_dump(mode="json")
    assert (await client.post(OBSERVATION_PATH, json={**body, "signature": "00" * 64})).status_code == 401
    observed = await client.post(OBSERVATION_PATH, json=body)
    assert observed.status_code == 200
    assert observed.json()["decision"]["reason"] == "qa_unverified"
    timestamp = format_utc_ms(service.now())
    qa = ImageQAEvidence(
        project_id=project, action_id=action_id, producer_id="qa", key_version=1, contract_digest=contract.digest(),
        image_repository=contract.image_repository, image_digest=image, suite_digest=contract.qa_suite_digest,
        report_digest="sha256:" + "c" * 64, started_at=timestamp, finished_at=timestamp,
    )

    def qa_packet(value):
        return SignedImageQA(evidence=value, signature=producer.sign(value.signing_bytes(QA_DOMAIN)).hex()).model_dump(mode="json")

    foreign_image = qa.model_copy(update={"image_digest": "sha256:" + "f" * 64})
    assert (await client.post(QA_PATH, json=qa_packet(foreign_image))).status_code == 403
    proven = await client.post(QA_PATH, json=qa_packet(qa))
    assert proven.status_code == 200
    assert proven.json()["decision"]["qa"] == "verified"
    assert proven.json()["decision"]["result"] == "consistent"
    evidence = await client.get(f"{ACTION_PATH}/{action_id}/signing-evidence", headers=operator)
    assert evidence.status_code == 200
    export = DeploymentEvidence.model_validate_json(evidence.content)
    assert export.action_id == action_id
    signer = Ed25519PrivateKey.generate()
    trust = DeploymentTrust(project_id=project, contract_digest=contract.digest(), agent=enrollment,
                            observer=observer_enrollment, qa_producer=producer_enrollment)
    receipt = sign_packet(export, trust, signer.public_key(), signer.sign, issued_at=format_utc_ms(service.now()))
    assert verify_packet(receipt, export, trust, signer.public_key()).action_id == action_id
    receipt_file = tmp_path / f"{action_id}.json"
    receipt_file.write_text(receipt.model_dump_json(), encoding="utf-8")
    trust_path = tmp_path / "trust.json"
    trust_path.write_text(trust.model_dump_json(), encoding="utf-8")
    signer_path = tmp_path / "public.pem"
    signer_path.write_bytes(signer.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
    monkeypatch.setattr(settings, "deployment_receipt_dir", str(tmp_path))
    monkeypatch.setattr(settings, "deployment_receipt_trust_path", str(trust_path))
    monkeypatch.setattr(settings, "deployment_receipt_public_key_path", str(signer_path))
    receipt_url = f"{ACTION_PATH}/{action_id}/receipt"
    published = await client.get(receipt_url, headers=operator)
    assert published.status_code == 200
    assert (await client.get(receipt_url, headers=foreign)).status_code == 404
    if path := os.environ.get("WORKFLO_QUALIFICATION_BROWSER_FIXTURE"):
        result = await client.get(f"{ACTION_PATH}/{action_id}", headers=operator)
        Path(path).write_text(json.dumps({"action": result.json(), "receipt": published.json()}), encoding="utf-8")
    receipt_file.write_text(receipt.model_copy(update={"payload": "AAAA"}).model_dump_json(), encoding="utf-8")
    assert (await client.get(receipt_url, headers=operator)).status_code == 503
    assert (await client.delete(root + "/keys/agent/1", headers=operator)).status_code == 204
    assert (await client.post(ACTION_PATH, json=packet)).status_code == 401
