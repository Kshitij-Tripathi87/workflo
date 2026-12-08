"""Lease consumer for the deployment operation, using existing control-plane sessions."""
import argparse
import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import httpx
from sqlalchemy import select, text
from workflo_schema.contracts.assurance import DeploymentTarget, Enrollment
from workflo_schema.contracts.common import format_utc_ms
from workflo_worker_host.deployment_adapter import (
    ExecutionCapability,
    KubernetesDeployment,
    TargetMismatch,
)

from app.db import (
    database,
    models,  # noqa: F401 (register referenced tables)
)
from app.db.deployment import (
    DeploymentAction,
    DeploymentDispatch,
    DeploymentKey,
    DeploymentPolicy,
)
from app.services import deployment_assurance as service

LEASE = timedelta(seconds=30)

@dataclass(frozen=True)
class Assignment:
    capability: ExecutionCapability
    generation: int

async def claim(db, project, target, worker_id):
    await service.project_context(db, project)
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:name, 0))"),
                     {"name": f"workflo-deployment-target:{project}:{target.digest()}"})
    timestamp = service.now()
    candidates = await db.scalars(select(DeploymentAction).where(
        DeploymentAction.project_id == project,
        DeploymentAction.phase.in_(["queued", "executing", "awaiting_observation"]),
        DeploymentAction.contract["target"]["uid"].as_string() == target.uid,
    ).order_by(DeploymentAction.admitted_at, DeploymentAction.id).with_for_update())
    for action in candidates:
        contract, intent = service.scopes(action)
        if contract.target != target:
            continue
        if action.phase == "awaiting_observation":
            await service.finalize_at_cutoff(db, action)
            if action.phase == "awaiting_observation":
                break
            continue
        dispatch = await db.get(DeploymentDispatch, (project, action.id), with_for_update=True)
        if dispatch.state == "leased" and dispatch.lease_end > timestamp:
            break
        previously_claimed = dispatch.generation > 0
        if not previously_claimed:
            key = await db.get(DeploymentKey, (project, intent.agent_id, intent.key_version),
                               with_for_update={"read": True})
            policy = await db.get(DeploymentPolicy, (project, intent.contract_id, intent.contract_version),
                                  with_for_update={"read": True})
            if (timestamp + LEASE > action.cutoff or key is None or key.revoked or policy is None or policy.revoked
                    or timestamp + LEASE > datetime.fromisoformat(
                        service.decode(Enrollment, key.enrollment).expires_at)):
                action.phase = "unavailable"
                dispatch.state = "done"
                await service.event(db, action, "unavailable", {"reason": "expired_or_revoked_authority"})
                continue
        dispatch.state = "leased"
        dispatch.generation += 1
        dispatch.worker_id = worker_id
        dispatch.lease_end = timestamp + LEASE
        action.phase = "executing"
        await service.event(db, action, "claimed", {"generation": dispatch.generation, "worker_id": worker_id})
        assignment = Assignment(ExecutionCapability(
            action_id=action.id, project_id=project, target=target,
            image=f"{contract.image_repository}@{intent.image_digest}",
            expires_at=dispatch.lease_end, inspect_only=previously_claimed,
        ), dispatch.generation)
        await db.commit()
        return assignment
    await db.commit()
    return None

async def complete(db, assignment, worker_id, status, resource_version):
    capability = assignment.capability
    await service.project_context(db, capability.project_id)
    key = (capability.project_id, capability.action_id)
    action = await db.get(DeploymentAction, key, with_for_update=True)
    dispatch = await db.get(DeploymentDispatch, key, with_for_update=True)
    timestamp = service.now()
    if (dispatch.state != "leased" or dispatch.worker_id != worker_id
            or dispatch.generation != assignment.generation or timestamp >= dispatch.lease_end):
        return False
    dispatch.state = "done"
    action.execution = {
        "adapter": "kubernetes-image-v1", "status": status, "resource_version": resource_version,
        "started_at": format_utc_ms(dispatch.lease_end - LEASE), "completed_at": format_utc_ms(timestamp),
        "requested_image": capability.image, "worker_id": worker_id,
    }
    action.phase = "unavailable" if status == "target_rejected" else "awaiting_observation"
    await service.event(db, action, "execution_recorded", action.execution)
    await service.finalize_at_cutoff(db, action)
    await db.commit()
    return True

async def run_once(adapter, worker_id):
    async with database.async_session_factory() as db:
        assignment = await claim(db, adapter.project_id, adapter.target, worker_id)
    if assignment is None:
        return
    version = None
    try:
        async with asyncio.timeout(20):
            result = await adapter.apply(assignment.capability)
        status, version = result.status, result.resource_version
    except TargetMismatch:
        status = "target_rejected"
    except (httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError, OSError):
        # An ambiguous acknowledgement cannot trigger a second mutation.
        status = "unknown"
    async with database.async_session_factory() as db:
        await complete(db, assignment, worker_id, status, version)

async def run(args):
    adapter = KubernetesDeployment(
        endpoint=args.endpoint, project_id=args.project, target=DeploymentTarget.model_validate_json(
            args.target.read_bytes()), token_path=args.token_file, ca_path=args.ca_file, read_only=False,
    )
    try:
        while True:
            await run_once(adapter, args.worker_id)
            if args.once:
                break
            await asyncio.sleep(2)
    finally:
        await adapter.close()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--worker-id", required=True)
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--target", required=True, type=Path)
    parser.add_argument("--token-file", required=True, type=Path)
    parser.add_argument("--ca-file", required=True, type=Path)
    parser.add_argument("--once", action="store_true")
    asyncio.run(run(parser.parse_args()))

if __name__ == "__main__":
    main()
