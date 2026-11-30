"""Pilot user-authenticated run API.

This additive surface deliberately leaves the API-key authenticated /v1 routes
unchanged. It admits metadata only; source acquisition and execution remain on
an enrolled customer runner.
"""

import hashlib
import json
import re
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field, HttpUrl, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError

from app.core.security import verify_bearer_token
from app.db.database import get_db
from app.db.models import TestRun, RunAttempt
from app.services.authorization import authorize_project
from app.services.dispatch_service import DispatchService

router = APIRouter(prefix="/v2", tags=["pilot-runs"])
_SHA1 = re.compile(r"^[0-9a-f]{40}$")


class SourceInput(BaseModel):
    provider: str = Field(pattern="^github$")
    repository: str = Field(min_length=1, max_length=255)
    commit: str

    @field_validator("commit")
    @classmethod
    def full_sha(cls, value: str) -> str:
        if not _SHA1.fullmatch(value):
            raise ValueError("commit must be exactly 40 lowercase hexadecimal characters")
        return value


class ProfileInput(BaseModel):
    id: str = Field(pattern="^python-pytest$")
    version: str = Field(min_length=1, max_length=32)


class PolicyInput(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    digest: str = Field(min_length=8, max_length=128)


class RunCreate(BaseModel):
    organization_id: str = Field(min_length=1, max_length=64)
    project_id: str = Field(min_length=1, max_length=64)
    source: SourceInput
    profile: ProfileInput
    policy: PolicyInput
    runner_pool: str = Field(default="default-linux-x86_64", max_length=128)


@router.post("/runs", status_code=201)
async def create_run(
    body: RunCreate,
    request: Request,
    authorization: Optional[str] = Header(None),
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
):
    if not idempotency_key or not 8 <= len(idempotency_key) <= 128:
        raise HTTPException(status_code=400, detail="Idempotency-Key is required and must be 8..128 characters")
    token, user = await verify_bearer_token(authorization, db)
    if "workflo:runs:create" not in (token.scopes or []):
        raise HTTPException(status_code=403, detail="Missing required scope")
    context = await authorize_project(db, user, body.organization_id, body.project_id, "run:create")
    canonical = body.model_dump(mode="json")
    fingerprint = hashlib.sha256(json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    service = DispatchService(db)
    existing = await service.find_run_by_idempotency(context.project.id, idempotency_key)
    if existing:
        if existing.spec_json.get("request_fingerprint") != fingerprint:
            raise HTTPException(status_code=409, detail="IDEMPOTENCY_CONFLICT")
        attempt = (await db.execute(select(RunAttempt).where(RunAttempt.run_id == existing.id))).scalars().first()
        return {"run_id": existing.id, "attempt_id": attempt.id if attempt else None, "status": existing.status, "replayed": True}
    spec = {"source": canonical["source"], "profile": canonical["profile"], "policy": canonical["policy"], "runner_pool": body.runner_pool, "request_fingerprint": fingerprint, "execution_backend": "strict_firecracker"}
    try:
        run, attempt, _outbox = await service.create_run_durable(context.project.id, spec, idempotency_key)
    except IntegrityError:
        # A concurrent request may win the unique project/key constraint after
        # the preflight lookup. Re-read and apply the same fingerprint rule.
        await db.rollback()
        existing = await service.find_run_by_idempotency(context.project.id, idempotency_key)
        if existing is None:
            raise HTTPException(status_code=409, detail="IDEMPOTENCY_RETRY_REQUIRED")
        if existing.spec_json.get("request_fingerprint") != fingerprint:
            raise HTTPException(status_code=409, detail="IDEMPOTENCY_CONFLICT")
        attempt = (await db.execute(select(RunAttempt).where(RunAttempt.run_id == existing.id))).scalars().first()
        return {"run_id": existing.id, "attempt_id": attempt.id if attempt else None, "status": existing.status, "replayed": True}
    return {"run_id": run.id, "attempt_id": attempt.id, "project_id": context.project.id, "status": run.status, "lifecycle_state": attempt.state, "source": body.source.model_dump(), "correlation_id": getattr(request.state, "request_id", str(uuid.uuid4()))}


@router.get("/runs/{run_id}")
async def get_run(run_id: str, organization_id: str, project_id: str, authorization: Optional[str] = Header(None), db: AsyncSession = Depends(get_db)):
    token, user = await verify_bearer_token(authorization, db)
    if "workflo:runs:read" not in (token.scopes or []):
        raise HTTPException(status_code=403, detail="Missing required scope")
    context = await authorize_project(db, user, organization_id, project_id, "run:read")
    run = (await db.execute(select(TestRun).where(TestRun.id == run_id, TestRun.project_id == context.project.id))).scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    attempt = (await db.execute(select(RunAttempt).where(RunAttempt.run_id == run.id).order_by(RunAttempt.attempt_number.desc()))).scalars().first()
    return {"run_id": run.id, "project_id": run.project_id, "status": run.status, "attempt": {"id": attempt.id, "state": attempt.state} if attempt else None, "summary": run.summary_json}
