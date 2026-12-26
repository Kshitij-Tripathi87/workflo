from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError

from workflo_schema.contracts import ExecutionReceipt, SignedReceiptV5, TaskLease


def lease_payload(**overrides):
    value = {
        "schema_version": "2",
        "runner_id": str(uuid4()),
        "project_id": str(uuid4()),
        "org_id": str(uuid4()),
        "run_id": str(uuid4()),
        "attempt_id": str(uuid4()),
        "lease_id": str(uuid4()),
        "generation": 1,
        "sequence": 1,
        "expires_at": "2026-12-26T08:00:00.000Z",
        "heartbeat_seconds": 15,
    }
    value.update(overrides)
    return value


def test_task_lease_accepts_v2_fencing_projection():
    lease = TaskLease.model_validate(lease_payload())
    assert lease.schema_version == "2"
    assert lease.generation == 1
    assert lease.sequence == 1


@pytest.mark.parametrize(
    "change",
    [
        {"generation": 0},
        {"generation": 4},
        {"sequence": 0},
        {"heartbeat_seconds": 0},
        {"heartbeat_seconds": 30},
        {"expires_at": "2026-12-26T08:00:00"},
        {"expires_at": "not-a-time"},
        {"unexpected": "field"},
    ],
)
def test_task_lease_rejects_invalid_or_ambiguous_values(change):
    with pytest.raises(ValidationError):
        TaskLease.model_validate(lease_payload(**change))


def test_execution_receipt_is_wire_compatible_with_signed_receipt_v5():
    payload = {
        "envelope": {
            "payload_type": "application/vnd.workflo.receipt.v5+json",
            "payload": "e30=",
            "signatures": [{"keyid": "key_1", "sig": "AA=="}],
        }
    }
    receipt = ExecutionReceipt.model_validate(payload)
    assert isinstance(receipt, SignedReceiptV5)
    assert receipt.model_dump(mode="json") == payload
