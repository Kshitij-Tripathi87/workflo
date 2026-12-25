"""Authenticated /v2 agent-mission surface.

Additive routes only: the existing dispatch router keeps its contract.
Every route reuses the workspace actor, organization role checks, project
visibility and the dispatch project RLS binding.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dispatch import ControlRoute, authorize, scope
from app.api.v1.workspaces import actor
from app.db.database import get_db
from app.services.agent_mission_service import (
    MissionService,
    activity_body,
    mission_body,
)

router = APIRouter(prefix="/v2", tags=["agent missions"], route_class=ControlRoute)
DB = Depends(get_db)
USER = Depends(actor)
KEY = Header(alias="Idempotency-Key", min_length=8, max_length=96, pattern=r"^[!-~]+$")


@router.get("/agent/registry")
async def registry(
    org: UUID,
    uid: str = USER,
    db: AsyncSession = DB,
):
    """List the approved built-in profile and its registry digest."""
    await authorize(db, uid, org, "projects.read")
    from app.services.agent_mission_service import _runtime

    mission_registry, _, _ = _runtime()
    snapshot = mission_registry.build_builtin_registry(str(org))
    profile = mission_registry.require_builtin_profile(
        snapshot, mission_registry.TASK_TYPE
    )
    return {
        "registry_digest": snapshot.digest(),
        "registry_version": snapshot.version,
        "profiles": [
            {
                "profile_id": profile.profile_id,
                "version": profile.version,
                "role": profile.role.value,
                "task_types": list(profile.task_types),
                "tool_ids": list(profile.tool_ids),
                "model_profile_id": profile.model_profile_id,
                "profile_digest": profile.digest(),
                "revoked": False,
            }
        ],
        "tools": [
            {
                "tool_id": tool.tool_id,
                "version": tool.version,
                "effect": tool.effect.value,
                "idempotent": tool.idempotent,
            }
            for tool in snapshot.tools
        ],
    }


@router.post("/runs/{run_id}/missions", status_code=201)
async def create_mission(
    run_id: UUID,
    org: UUID,
    project: UUID,
    review: bool = False,
    key: str = KEY,
    uid: str = USER,
    db: AsyncSession = DB,
):
    """Create (and locally execute) the fixed admission-consistency mission."""
    await scope(db, uid, org, project, "runs.submit")
    mission, tasks = await MissionService(db).create(
        run_id=str(run_id),
        project_id=str(project),
        org_id=str(org),
        user_id=uid,
        idempotency_key=key,
        review=review,
    )
    return mission_body(mission, tasks)


@router.get("/runs/{run_id}/missions")
async def list_missions(
    run_id: UUID,
    org: UUID,
    project: UUID,
    uid: str = USER,
    db: AsyncSession = DB,
):
    await scope(db, uid, org, project, "projects.read")
    service = MissionService(db)
    rows = await service.for_run(str(run_id), str(project))
    out = []
    for row in rows:
        out.append(mission_body(row, await service.tasks(row.id)))
    return {"items": out}


@router.get("/missions/{mission_id}")
async def mission_detail(
    mission_id: UUID,
    org: UUID,
    project: UUID,
    uid: str = USER,
    db: AsyncSession = DB,
):
    await scope(db, uid, org, project, "projects.read")
    service = MissionService(db)
    row = await service.get(str(mission_id), str(project))
    return mission_body(row, await service.tasks(row.id))


@router.get("/missions/{mission_id}/activity")
async def mission_activity(
    mission_id: UUID,
    org: UUID,
    project: UUID,
    after_seq: int = Query(0, ge=0, le=1_000_000),
    limit: int = Query(50, ge=1, le=100),
    uid: str = USER,
    db: AsyncSession = DB,
):
    await scope(db, uid, org, project, "projects.read")
    service = MissionService(db)
    await service.get(str(mission_id), str(project))
    rows = await service.activity(str(mission_id), str(project), after_seq, limit)
    return {"items": [activity_body(row) for row in rows]}
