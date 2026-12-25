"""Require a fresh runner proof as well as project API scope for hosted plans."""
from dataclasses import dataclass
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.database import get_db
from sqlalchemy import text

from app.core.config import settings
from app.core.startup_guards import is_production


@dataclass(frozen=True)
class PlanAuthority:
    runner_id: UUID
    public_key: str
    project_id: str
    run_id: str
    attempt_id: str
    lease_id: UUID
    generation: int

    async def check(self, db):
        from app.api.dispatch import bind

        await bind(db, self.project_id)
        # The lock lasts until reservation commit, never across provider I/O.
        # Repeat after settlement to fence a cancelled or reassigned caller.
        result = await db.execute(text("""
            SELECT 1 FROM dispatch_outbox o
            JOIN enrolled_runners r ON r.id=o.runner_id AND r.project_id=o.project_id
            WHERE o.project_id=wf_dispatch_project() AND r.id=:runner
            AND r.public_key=:key AND r.status <> 'revoked'
            AND o.attempt_id=:attempt AND o.run_id=:run
            AND o.lease_id=:lease AND o.generation=:generation
            AND o.state='leased' AND o.stop_reason IS NULL
            AND o.claimed_until > clock_timestamp() AT TIME ZONE 'UTC'
            FOR UPDATE OF r,o
        """), dict(runner=self.runner_id, key=self.public_key, attempt=self.attempt_id,
                   run=self.run_id, lease=self.lease_id, generation=self.generation))
        if result.scalar_one_or_none() != 1:
            raise HTTPException(409, "INFERENCE_LEASE_STALE")


async def plan_key(request: Request, db: AsyncSession = Depends(get_db)):
    """Authenticate the runner first. Signed requests never enable global lookup."""
    from app.core.security import _extract_api_key, require_api_key, require_scope
    from app.services.api_key_service import ApiKeyService
    from app.api.dispatch import principal

    if not request.headers.get("authorization"):
        if is_production(settings) or settings.inference_require_runner:
            raise HTTPException(401, "RUNNER_REQUIRED")
        key = await require_api_key(request, db)
        return await require_scope("run_tests")(key)
    # The existing proof covers the exact HTTP body, path and request key.
    runner = await principal(request, db)
    key = await ApiKeyService(db).validate_key(
        _extract_api_key(request), project_id=str(runner["project_id"])
    )
    if not key:
        raise HTTPException(401, "INVALID_PROJECT_KEY")
    request.state.inference_runner = runner
    request.state.api_key = key
    return await require_scope("run_tests")(key)


async def authorize_plan(db, request, project_id, session_id):
    runner = getattr(request.state, "inference_runner", None)
    if runner is None:
        if is_production(settings) or settings.inference_require_runner:
            raise HTTPException(401, "RUNNER_REQUIRED")
        return None
    if str(runner["project_id"]) != project_id:
        raise HTTPException(403, "RUNNER_PROJECT_MISMATCH")
    try:
        attempt, lease, generation = request.headers["Idempotency-Key"].split(":")
        authority = PlanAuthority(
            runner["id"], runner["public_key"], project_id, str(UUID(session_id)),
            str(UUID(attempt)), UUID(lease), int(generation),
        )
        if not 1 <= authority.generation <= 3:
            raise ValueError
    except (KeyError, ValueError):
        raise HTTPException(403, "INVALID_INFERENCE_BINDING") from None
    await authority.check(db)
    return authority
