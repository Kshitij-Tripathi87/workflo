"""Tests for the Deployment Assurance vertical slice (D-AUTH-1).

Covers: agent registration, contract creation, admission (valid, wrong
key, replay, disallowed operation, out-of-scope, revoked agent),
reconciliation (pending / consistent / inconsistent), and receipt
signing + verification (including tamper detection).

Dev-only notes baked into assertions: the signer path requires
WORKFLO_SIGNER_DEV_KEYS=1 (set below); no PostgreSQL/KVM/production
claims are exercised here — SQLite test DB only.

IMPLEMENTED_UNVERIFIED until CI accepts it.
"""

import os

# The signer refuses to store dev keys unless this flag is on; the demo
# slice turns it on explicitly for the test run.
os.environ.setdefault("WORKFLO_SIGNER_DEV_KEYS", "1")

import asyncio
import base64

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import select

from app.services.action_service import canonical_request_string, digest_params

TARGET_SCOPE = {"namespace": "demo", "cluster": "kind-demo", "generation": "1"}
OPERATION = "deploy"
PARAMS = {"image": "workflo/demo:1", "replicas": 1}


def _demo_headers(client):
    resp = client.post("/v1/auth/demo-token")
    assert resp.status_code == 200, resp.text
    return {"X-API-Key": resp.json()["api_key"]}


def _project_id_of(client, headers):
    """Resolve the demo project id from the demo-token ApiKey row.

    The canonical signed request string embeds project_id, so tests need
    the real id; the demo-token key row is the honest source for it.
    """
    raw_key = headers["X-API-Key"]
    from app.db import database
    from app.db.models import ApiKey

    async def _lookup():
        async with database.async_session_factory() as db:
            stmt = select(ApiKey).where(ApiKey.label == "demo-token")
            row = (await db.execute(stmt)).scalars().first()
            return str(row.project_id) if row is not None else ""

    return asyncio.run(_lookup())


def _make_agent_keypair():
    private_key = Ed25519PrivateKey.generate()
    public_b64 = base64.b64encode(
        private_key.public_key().public_bytes_raw()
    ).decode()
    return private_key, public_b64


def _signed_request(
    private_key, project_id, operation=OPERATION, target_scope=TARGET_SCOPE,
    params=None, nonce="nonce-1", timestamp="2026-12-10T00:00:00Z",
):
    params = params if params is not None else PARAMS
    request_string = canonical_request_string(
        project_id, operation, target_scope, digest_params(params), nonce, timestamp
    )
    signature_b64 = base64.b64encode(
        private_key.sign(request_string.encode("utf-8"))
    ).decode()
    return {
        "operation": operation,
        "target_scope": target_scope,
        "params": params,
        "signature_b64": signature_b64,
        "nonce": nonce,
        "timestamp": timestamp,
    }


def _setup_agent_and_contract(client, headers, private_key, public_b64,
                              operations=(OPERATION,), scope=TARGET_SCOPE):
    resp = client.post(
        "/v1/assurance/agents",
        json={"name": "demo-agent", "public_key_b64": public_b64,
              "scopes": ["deploy"]},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    key_id = resp.json()["key_id"]
    resp = client.post(
        "/v1/assurance/contracts",
        json={"name": "deploy-contract", "agent_key_id": key_id,
              "allowed_operations": list(operations),
              "target_scope": scope},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["contract_digest"]
    return key_id, resp.json()["contract_id"]


def _admit(client, headers, private_key, key_id, project_id, nonce="nonce-1", **kw):
    body = _signed_request(private_key, project_id, nonce=nonce, **kw)
    body["agent_key_id"] = key_id
    resp = client.post("/v1/assurance/actions", json=body, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _admitted_action(client, headers, private_key, key_id, project_id, nonce):
    data = _admit(client, headers, private_key, key_id, project_id, nonce=nonce)
    assert data["status"] == "admitted", data
    return data["action_id"]


def _observe(client, headers, action_id, observer="obs-1", generation="1",
             resource_version="10"):
    resp = client.post(
        f"/v1/assurance/actions/{action_id}/observations",
        json={"observer_id": observer,
              "payload": {"observer": observer, "action_id": action_id,
                          "deployment_uid": "dep-1",
                          "observed_generation": generation,
                          "resource_version": resource_version}},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_full_admission_flow(client):
    """Register + contract + valid signed action -> admitted."""
    headers = _demo_headers(client)
    project_id = _project_id_of(client, headers)
    private_key, public_b64 = _make_agent_keypair()
    key_id, _ = _setup_agent_and_contract(client, headers, private_key, public_b64)
    data = _admit(client, headers, private_key, key_id, project_id)
    assert data["status"] == "admitted", data
    assert data["action_id"]
    assert data["admission_reason"]


def test_wrong_key_signature_rejected(client):
    headers = _demo_headers(client)
    project_id = _project_id_of(client, headers)
    private_key, public_b64 = _make_agent_keypair()
    key_id, _ = _setup_agent_and_contract(client, headers, private_key, public_b64)
    wrong_key = Ed25519PrivateKey.generate()
    data = _admit(client, headers, wrong_key, key_id, project_id)
    assert data["status"] == "rejected", data
    assert "signature" in data["admission_reason"]


def test_replay_nonce_rejected(client):
    headers = _demo_headers(client)
    project_id = _project_id_of(client, headers)
    private_key, public_b64 = _make_agent_keypair()
    key_id, _ = _setup_agent_and_contract(client, headers, private_key, public_b64)
    first = _admit(client, headers, private_key, key_id, project_id, nonce="same-nonce")
    assert first["status"] == "admitted", first
    replay = _admit(client, headers, private_key, key_id, project_id, nonce="same-nonce")
    assert replay["status"] == "rejected", replay
    assert "replay" in replay["admission_reason"]


def test_operation_not_in_contract_rejected(client):
    headers = _demo_headers(client)
    project_id = _project_id_of(client, headers)
    private_key, public_b64 = _make_agent_keypair()
    key_id, _ = _setup_agent_and_contract(
        client, headers, private_key, public_b64, operations=["deploy"]
    )
    data = _admit(client, headers, private_key, key_id, project_id,
                  operation="rollback")
    assert data["status"] == "rejected", data
    assert "operation" in data["admission_reason"]


def test_target_scope_outside_contract_rejected(client):
    headers = _demo_headers(client)
    project_id = _project_id_of(client, headers)
    private_key, public_b64 = _make_agent_keypair()
    key_id, _ = _setup_agent_and_contract(client, headers, private_key, public_b64)
    outside = dict(TARGET_SCOPE, namespace="other")
    data = _admit(client, headers, private_key, key_id, project_id,
                  target_scope=outside)
    assert data["status"] == "rejected", data


def test_revoked_agent_rejected(client):
    headers = _demo_headers(client)
    project_id = _project_id_of(client, headers)
    private_key2, public_b64_2 = _make_agent_keypair()
    resp = client.post(
        "/v1/assurance/agents",
        json={"name": "revoke-me", "public_key_b64": public_b64_2,
              "scopes": ["deploy"]},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    agent_id = resp.json()["agent_id"]
    key_id2 = resp.json()["key_id"]
    resp = client.post(
        "/v1/assurance/contracts",
        json={"name": "revoke-contract", "agent_key_id": key_id2,
              "allowed_operations": ["deploy"], "target_scope": TARGET_SCOPE},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text

    resp = client.delete(f"/v1/assurance/agents/{agent_id}", headers=headers)
    assert resp.status_code == 200, resp.text

    data = _admit(client, headers, private_key2, key_id2, project_id)
    assert data["status"] == "rejected", data
    assert "inactive" in data["admission_reason"]


def test_reconcile_zero_observations_pending(client):
    headers = _demo_headers(client)
    project_id = _project_id_of(client, headers)
    private_key, public_b64 = _make_agent_keypair()
    key_id, _ = _setup_agent_and_contract(client, headers, private_key, public_b64)
    action_id = _admitted_action(client, headers, private_key, key_id, project_id,
                                 nonce="obs-0")
    resp = client.post(f"/v1/assurance/actions/{action_id}/reconcile", headers=headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["verdict"] == "pending", data
    assert data["action_status"] == "executing", data


def test_reconcile_matching_observation_consistent(client):
    headers = _demo_headers(client)
    project_id = _project_id_of(client, headers)
    private_key, public_b64 = _make_agent_keypair()
    key_id, _ = _setup_agent_and_contract(client, headers, private_key, public_b64)
    action_id = _admitted_action(client, headers, private_key, key_id, project_id,
                                 nonce="obs-1")
    _observe(client, headers, action_id, generation="1")
    resp = client.post(f"/v1/assurance/actions/{action_id}/reconcile", headers=headers)
    data = resp.json()
    assert data["verdict"] == "consistent", data
    assert data["action_status"] == "succeeded", data


def test_reconcile_generation_mismatch_inconsistent(client):
    headers = _demo_headers(client)
    project_id = _project_id_of(client, headers)
    private_key, public_b64 = _make_agent_keypair()
    key_id, _ = _setup_agent_and_contract(client, headers, private_key, public_b64)
    action_id = _admitted_action(client, headers, private_key, key_id, project_id,
                                 nonce="obs-2")
    _observe(client, headers, action_id, generation="2", resource_version="11")
    resp = client.post(f"/v1/assurance/actions/{action_id}/reconcile", headers=headers)
    data = resp.json()
    assert data["verdict"] == "inconsistent", data
    assert data["action_status"] == "failed", data


def test_receipt_sign_verify_and_tamper(client):
    headers = _demo_headers(client)
    project_id = _project_id_of(client, headers)
    private_key, public_b64 = _make_agent_keypair()
    key_id, _ = _setup_agent_and_contract(client, headers, private_key, public_b64)
    action_id = _admitted_action(client, headers, private_key, key_id, project_id,
                                 nonce="rcpt-1")

    # Sign before decision -> 409
    resp = client.get(f"/v1/assurance/actions/{action_id}/receipt", headers=headers)
    assert resp.status_code == 409, resp.text

    # Matching observation + reconcile -> succeeded
    _observe(client, headers, action_id, generation="1")
    resp = client.post(f"/v1/assurance/actions/{action_id}/reconcile", headers=headers)
    assert resp.json()["action_status"] == "succeeded", resp.text

    # Sign
    resp = client.get(f"/v1/assurance/actions/{action_id}/receipt", headers=headers)
    assert resp.status_code == 200, resp.text
    receipt = resp.json()
    assert receipt["statement"]["statement_type"] == "workflo-receipt/v1"
    assert receipt["algorithm"] == "Ed25519"

    # Public key endpoint for offline verification
    resp = client.get(
        f"/v1/assurance/actions/{action_id}/receipt/public-key", headers=headers
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["public_key_b64"]

    # Verify via the service, with the receipt dict exactly as returned
    from app.db import database
    from app.services.signer_service import verify_receipt

    async def _verify(receipt_dict):
        async with database.async_session_factory() as db:
            return await verify_receipt(db, project_id, receipt_dict)

    assert asyncio.run(_verify(receipt)) is True

    # Tampered statement must fail verification
    tampered = dict(receipt)
    tampered["statement"] = dict(
        receipt["statement"], decision={"verdict": "consistent", "reason": "tampered"}
    )
    assert asyncio.run(_verify(tampered)) is False
