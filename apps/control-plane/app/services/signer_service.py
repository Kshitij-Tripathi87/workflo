"""Signer service for the demo environment (D-AUTH-1 slice).

REWRITE of the broken snapshot ``signer.py``: real Ed25519 signing and
verification, no placeholder validation, no missing imports.

CUSTODY WARNING (Master Plan §15.1): production receipt-signing keys
live in Vault/HSM. This module stores the project signer's Ed25519
PRIVATE key base64 in the ``signer_keys`` table, which is a DEV/DEMO-ONLY
custody path. Every write is gated on ``WORKFLO_SIGNER_DEV_KEYS=1``
(default off); the table must never exist in a production deployment.

Signing rules:
- a receipt is only ever signed for an action that has a decision
  (``execution_result`` present) — undecided or rejected actions are
  refused (409 at the API layer);
- the signed payload is the canonical JSON of the statement dict, never
  an arbitrary caller-supplied payload.

IMPLEMENTED_UNVERIFIED until CI accepts it (demo slice, honest label).
"""

from __future__ import annotations

import base64
import json
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.db.models import Action, ActionContract, Receipt, SignerKey
from app.services.reconciliation_service import list_observations
from app.services.action_service import canonical_json


def dev_keys_enabled() -> bool:
    """True only when WORKFLO_SIGNER_DEV_KEYS=1 (dev/demo environments)."""
    import os

    return os.getenv("WORKFLO_SIGNER_DEV_KEYS") == "1"


async def generate_project_key(db: AsyncSession, project_id: str) -> SignerKey:
    """Generate and store the project signer key (dev-only custody path).

    The private key NEVER leaves this module's storage; callers receive
    the SignerKey row (its ``key_id``/version), not key material.
    """
    if not dev_keys_enabled():
        raise RuntimeError(
            "WORKFLO_SIGNER_DEV_KEYS=1 is required to create dev signer keys; "
            "production custody is Vault/HSM (Master Plan §15.1)"
        )
    stmt = select(SignerKey).where(SignerKey.project_id == project_id)
    existing = (await db.execute(stmt)).scalars().first()
    if existing is not None:
        return existing
    private_key = Ed25519PrivateKey.generate()
    key = SignerKey(
        id=str(uuid.uuid4()),
        project_id=project_id,
        private_key_b64=base64.b64encode(
            private_key.private_bytes_raw()
        ).decode("utf-8"),
        key_version=1,
    )
    db.add(key)
    await db.commit()
    await db.refresh(key)
    return key


def _load_private_key(key_row: SignerKey) -> Ed25519PrivateKey:
    return Ed25519PrivateKey.from_private_bytes(
        base64.b64decode(key_row.private_key_b64)
    )


def public_key_b64(key_row: SignerKey) -> str:
    """Base64 Ed25519 public key derived from the stored private key
    (dev-only derivation; production publishes the key from Vault)."""
    return base64.b64encode(
        _load_private_key(key_row).public_key().public_bytes_raw()
    ).decode("utf-8")


async def get_project_key(db: AsyncSession, project_id: str) -> SignerKey | None:
    stmt = select(SignerKey).where(SignerKey.project_id == project_id)
    return (await db.execute(stmt)).scalars().first()


async def sign_receipt(
    db: AsyncSession, project_id: str, action_id: str
) -> tuple[Receipt, dict]:
    """Sign and store the receipt for a decided action.

    Returns (Receipt row, receipt dict). Raises ValueError when the
    action does not exist in the project or has no decision yet — a
    receipt is never signed for an undecided or rejected action.
    """
    action = await db.get(Action, action_id)
    if action is None or action.project_id != project_id:
        raise ValueError("action not found in this project")
    if action.status == "rejected" or action.execution_result is None:
        raise ValueError(
            "action has no recorded decision; refusing to sign an "
            "undecided or rejected action"
        )
    key_row = await get_project_key(db, project_id)
    if key_row is None:
        key_row = await generate_project_key(db, project_id)
    private_key = _load_private_key(key_row)

    observations = await list_observations(db, action_id)
    contract = (
        await db.get(ActionContract, action.contract_id) if action.contract_id else None
    )
    statement = {
        "statement_type": "workflo-receipt/v1",
        "action_id": action_id,
        "contract_digest": (
            contract.contract_digest if contract is not None else ""
        ),
        "decision": action.execution_result,
        "observation_digests": sorted(o.payload_digest for o in observations),
        "decision_time": datetime.utcnow().isoformat() + "Z",
        "signer_key_id": f"dev-{key_row.key_version}",
    }
    signature = private_key.sign(canonical_json(statement).encode("utf-8"))
    receipt = Receipt(
        id=str(uuid.uuid4()),
        action_id=action_id,
        statement=statement,
        signature=signature.hex(),
        key_id=statement["signer_key_id"],
        algorithm="Ed25519",
    )
    db.add(receipt)
    await db.commit()
    await db.refresh(receipt)
    return receipt, receipt_to_dict(receipt)


def receipt_to_dict(receipt: Receipt) -> dict:
    """The wire shape of a receipt (what verifiers check offline)."""
    return {
        "action_id": receipt.action_id,
        "statement": receipt.statement,
        "signature": receipt.signature,
        "key_id": receipt.key_id,
        "algorithm": receipt.algorithm,
    }


async def verify_receipt(
    db: AsyncSession, project_id: str, receipt_dict: dict
) -> bool:
    """Recompute the canonical statement JSON and verify the Ed25519
    signature against the project signer's public key. Tampering with
    any statement field (or the signature) makes this return False."""
    key_row = await get_project_key(db, project_id)
    if key_row is None:
        return False
    try:
        statement = dict(receipt_dict.get("statement") or {})
        signature = bytes.fromhex(receipt_dict.get("signature") or "")
        public_key = _load_private_key(key_row).public_key()
        public_key.verify(signature, canonical_json(statement).encode("utf-8"))
        return True
    except Exception:
        # Invalid hex, wrong length, InvalidSignature, malformed dict —
        # every failure mode is "not verified", never an error surface.
        return False
