"""Observation recording + pure reconciliation evaluation (D-AUTH-1 slice).

REWRITE of the broken snapshot ``reconciliation.py``: the good idea (a
pure, deterministic evaluation function with no DB and no LLM) is kept;
the broken parts (unimported ``uuid``, an ``"inconclusive"`` verdict
outside the declared Literal, references to a nonexistent RunEvent
model) are gone.

Rule version semantics (``rule_version``):
    The identifier of the reconciliation rule set that produced a
    verdict. ``eval-v1`` (this module) means: required observation fields
    present, observed_generation equals the intended generation, and the
    image digest matches when the contract specifies one. A future rule
    set bumps the version so persisted decisions remain interpretable
    after the rules change.

IMPLEMENTED_UNVERIFIED until CI accepts it (demo slice, honest label).
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Action, Observation
from app.services.action_service import canonical_json

RULE_VERSION = "eval-v1"

VALID_VERDICTS = ("consistent", "inconsistent", "pending", "indeterminate")


@dataclass
class ReconciliationResult:
    """Outcome of evaluating observations against a contract + action."""

    verdict: str  # 'consistent' | 'inconsistent' | 'pending' | 'indeterminate'
    reason: str
    observation_count: int
    rule_version: str


def evaluate(
    rule_version: str,
    contract: dict,
    action: dict,
    observations: list[dict],
    decision_time: datetime,
) -> ReconciliationResult:
    """PURE evaluation: no DB, no I/O, deterministic for identical inputs.

    ``observations`` are payload dicts, each expected to carry: observer,
    action_id, deployment_uid, observed_generation, resource_version and
    (when the contract specifies an image digest) image_digest.
    """
    if rule_version != RULE_VERSION:
        return ReconciliationResult(
            verdict="indeterminate",
            reason=f"unknown rule_version {rule_version!r}",
            observation_count=len(observations),
            rule_version=rule_version,
        )

    if not observations:
        return ReconciliationResult(
            verdict="pending",
            reason="zero observations recorded",
            observation_count=0,
            rule_version=rule_version,
        )

    # Required fields per observation.
    required = ("observer", "action_id", "deployment_uid", "observed_generation")
    for obs in observations:
        missing = [f for f in required if f not in obs or obs[f] in (None, "")]
        if missing:
            return ReconciliationResult(
                verdict="indeterminate",
                reason=f"observation missing required fields: {','.join(missing)}",
                observation_count=len(observations),
                rule_version=rule_version,
            )

    # Conflicting duplicates: same (observer, deployment_uid) with
    # different resource_version means the observers themselves disagree.
    seen: dict[tuple[str, str], str] = {}
    for obs in observations:
        key = (str(obs["observer"]), str(obs["deployment_uid"]))
        rv = str(obs.get("resource_version", ""))
        if key in seen and seen[key] != rv:
            return ReconciliationResult(
                verdict="indeterminate",
                reason=(
                    f"conflicting observations from {key[0]} for {key[1]} "
                    f"(resource_version {seen[key]} vs {rv})"
                ),
                observation_count=len(observations),
                rule_version=rule_version,
            )
        seen[key] = rv

    # Generation match against the intended generation on the action.
    intended_generation = action.get("intended_generation")
    if intended_generation is None:
        return ReconciliationResult(
            verdict="indeterminate",
            reason="action carries no intended_generation to reconcile against",
            observation_count=len(observations),
            rule_version=rule_version,
        )
    for obs in observations:
        if str(obs["observed_generation"]) != str(intended_generation):
            return ReconciliationResult(
                verdict="inconsistent",
                reason=(
                    f"generation mismatch: intended {intended_generation}, "
                    f"observed {obs['observed_generation']} "
                    f"by {obs['observer']}"
                ),
                observation_count=len(observations),
                rule_version=rule_version,
            )

    # Image digest match when the contract specifies one.
    expected_digest = (contract or {}).get("image_digest")
    if expected_digest:
        for obs in observations:
            if obs.get("image_digest") != expected_digest:
                return ReconciliationResult(
                    verdict="inconsistent",
                    reason=(
                        f"image digest mismatch: expected {expected_digest}, "
                        f"observed {obs.get('image_digest')} by {obs['observer']}"
                    ),
                    observation_count=len(observations),
                    rule_version=rule_version,
                )

    return ReconciliationResult(
        verdict="consistent",
        reason=(
            f"all {len(observations)} observation(s) match intended "
            f"generation {intended_generation}"
        ),
        observation_count=len(observations),
        rule_version=rule_version,
    )


async def record_decision(
    db: AsyncSession, action_id: str, result: ReconciliationResult
) -> Action:
    """Persist the reconciliation decision onto the action.

    status='succeeded' iff verdict=='consistent'; 'failed' for any other
    terminal verdict; 'pending' leaves the action in 'executing' (no
    decision has actually been made yet).
    """
    action = await db.get(Action, action_id)
    if action is None:
        raise ValueError(f"action {action_id} not found")
    action.execution_result = {
        "verdict": result.verdict,
        "reason": result.reason,
        "rule_version": result.rule_version,
        "observation_count": result.observation_count,
        "decision_time": datetime.utcnow().isoformat(),
    }
    if result.verdict == "consistent":
        action.status = "succeeded"
    elif result.verdict == "pending":
        action.status = "executing"
    else:
        action.status = "failed"
    await db.commit()
    await db.refresh(action)
    return action


async def record_observation(
    db: AsyncSession, action_id: str, observer_id: str, payload: dict
) -> Observation:
    """Persist one observation with its canonical-payload digest."""
    observation = Observation(
        id=str(uuid.uuid4()),
        action_id=action_id,
        observer_id=observer_id,
        payload=payload,
        payload_digest=hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest(),
    )
    db.add(observation)
    await db.commit()
    await db.refresh(observation)
    return observation


async def list_observations(db: AsyncSession, action_id: str) -> list[Observation]:
    stmt = (
        select(Observation)
        .where(Observation.action_id == action_id)
        .order_by(Observation.created_at.asc())
    )
    return list((await db.execute(stmt)).scalars().all())
