"""Verify the assurance route fails closed without a forced-RLS store."""
from datetime import UTC, datetime, timedelta

from app.main import create_app
from fastapi.testclient import TestClient
from workflo_schema.contracts.assurance import ACTION_PATH
from workflo_schema.contracts.common import format_utc_ms


def test_deployment_submission_denies_unsafe_store_and_ambiguous_json():
    timestamp = datetime.now(UTC)
    signed = {
        "intent": {
            "project_id": "project", "agent_id": "agent", "key_version": 1, "contract_id": "demo",
            "contract_version": 1, "contract_digest": "sha256:" + "a" * 64,
            "target": {"cluster": "demo", "namespace": "demo", "deployment": "demo", "container": "app", "uid": "uid"},
            "image_digest": "sha256:" + "b" * 64, "issued_at": format_utc_ms(timestamp),
            "expires_at": format_utc_ms(timestamp + timedelta(seconds=30)),
            "nonce": "n" * 32, "idempotency_key": "i" * 32,
        },
        "signature": "00" * 64,
    }
    client = TestClient(create_app())
    response = client.post(ACTION_PATH, json=signed)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "ASSURANCE_STORE_UNAVAILABLE"
    response = client.post(ACTION_PATH, content=b'{"intent":{},"intent":{}}')
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_ASSURANCE_BODY"
