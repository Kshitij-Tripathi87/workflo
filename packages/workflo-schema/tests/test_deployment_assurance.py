from datetime import UTC, datetime

import pytest
from pydantic import ValidationError
from workflo_schema.contracts.assurance import (
    DeploymentContract,
    DeploymentIntent,
    DeploymentObservation,
    DeploymentTarget,
    admitted,
    fresh,
    reconcile,
)

IMAGE = "sha256:" + "a" * 64
TARGET = DeploymentTarget(cluster="demo", namespace="demo", deployment="demo", container="app", uid="uid")
ISSUED = "2026-12-08T12:00:00.000Z"
EXPIRES = "2026-12-08T12:02:00.000Z"


@pytest.fixture
def subject():
    contract = DeploymentContract(contract_id="demo", version=1, target=TARGET, image_repository="registry.test/demo",
                                  allowed_digests=(IMAGE,), observer_id="observer", require_qa_evidence=False)
    intent = DeploymentIntent(project_id="project", agent_id="agent", key_version=1, contract_id="demo",
                              contract_version=1, contract_digest=contract.digest(), target=TARGET, image_digest=IMAGE,
                              issued_at=ISSUED, expires_at=EXPIRES, nonce="n" * 24, idempotency_key="i" * 24)
    observation = DeploymentObservation(project_id="project", action_id="act_demo", observer_id="observer",
                                        key_version=1, target=TARGET, resource_version="9", observed_at=ISSUED,
                                        nonce="x" * 24, image=f"registry.test/demo@{IMAGE}", rollout_ready=True)
    return contract, intent, observation


@pytest.mark.parametrize(("variant", "elapsed", "expected"), [
    ("match", False, "consistent"),
    ("missing", False, "pending"),
    ("missing", True, "indeterminate"),
    ("mismatch", True, "inconsistent"),
    ("unready", False, "pending"),
    ("unready", True, "indeterminate"),
    ("qa-required", True, "indeterminate"),
])
def test_deterministic_decision(subject, variant, elapsed, expected):
    contract, intent, observation = subject
    if variant == "missing":
        observation = None
    elif variant == "mismatch":
        observation = observation.model_copy(update={"image": "registry.test/demo:latest"})
    elif variant == "unready":
        observation = observation.model_copy(update={"rollout_ready": False})
    elif variant == "qa-required":
        contract = contract.model_copy(update={"require_qa_evidence": True})
    assert reconcile(contract, intent, observation, cutoff_reached=elapsed).result == expected


def test_exact_contract_and_round_trip(subject):
    contract, intent, _ = subject
    assert DeploymentIntent.model_validate_json(intent.model_dump_json()).digest() == intent.digest()
    assert admitted(intent, contract)
    assert not admitted(intent.model_copy(update={"contract_version": 2}), contract)
    assert not admitted(intent.model_copy(update={"target": TARGET.model_copy(update={"uid": "other"})}), contract)
    assert not admitted(intent, contract.model_copy(update={"require_action_approval": True}))
    with pytest.raises(ValidationError):
        DeploymentIntent.model_validate({**intent.model_dump(), "image_digest": "latest"})
    with pytest.raises(ValidationError):
        DeploymentIntent.model_validate({**intent.model_dump(), "shell": "unexpected"})


def test_timestamp_boundary():
    assert fresh(ISSUED, EXPIRES, datetime(2026, 12, 8, 12, 0, 0, tzinfo=UTC))
    assert not fresh(ISSUED, EXPIRES, datetime(2026, 12, 8, 12, 2, 0, tzinfo=UTC))
    assert not fresh(ISSUED, EXPIRES, datetime(2026, 12, 8, 11, 59, 54, tzinfo=UTC))
