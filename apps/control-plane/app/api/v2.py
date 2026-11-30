"""Pilot user-authenticated run API.

Phase 1 admits and reports run requests only. It deliberately does NOT create
dispatch-outbox rows, attempts, or sandbox execution work. The /v1 execution
path remains unchanged.
"""

import hashlib
import json
import re
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError

from app.core.security import verify_bearer_token
from app.db.database import get_db, set_user_context
from app.db.models import TestRun, User
from app.services.authorization import authorize_project

router = APIRouter(prefix="/v2", tags=["pilot-runs"])
_SHA1 = re.compile(r"^[0-9a-f]{40}$")


class StrictRunInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceInput(StrictRunInput):
    provider: str = Field(pattern="^github$")
    repository: str = Field(min_length=1, max_length=255)
    commit: str

    @field_validator("commit")
    @classmethod
    def full_sha(cls, value: str) -> str:
        if not _SHA1.fullmatch(value):
            raise ValueError("commit must be exactly 40 lowercase hexadecimal characters")
        return value


class ProfileInput(StrictRunInput):
    id: str = Field(pattern="^python-pytest$")
    version: str = Field(min_length=1, max_length=32)


class PolicyInput(StrictRunInput):
    id: str = Field(min_length=1, max_length=128)
    digest: str = Field(min_length=8, max_length=128)


class RunCreate(StrictRunInput):
    organization_id: str = Field(min_length=1, max_length=64)
    project_id: str = Field(min_length=1, max_length=64)
    source: SourceInput
    profile: ProfileInput
    policy: PolicyInput
    runner_pool: str = Field(default="default-linux-x86_64", max_length=128)


def _fingerprint(canonical: dict) -> str:
    return hashlib.sha256(
        json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _run_response(run: TestRun, replayed: bool, correlation_id: str) -> dict:
    spec = run.spec_json if isinstance(run.spec_json, dict) else {}
    return {
        "run_id": run.id,
        "project_id": run.project_id,
        "status": run.status,
        "source": spec.get("source"),
        "replayed": replayed,
        "correlation_id": correlation_id,
    }


@router.post("/runs", status_code=201)
async def create_run(
    body: RunCreate,
    request: Request,
    authorization: Optional[str] = Header(None),
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
):
    if not idempotency_key or not 8 <= len(idempotency_key) <= 128:
        raise HTTPException(
            status_code=400,
            detail="Idempotency-Key is required and must be 8..128 characters",
        )

    token, user = await verify_bearer_token(authorization, db)
    user_id = str(user.id)
    if "workflo:runs:create" not in (token.scopes or []):
        raise HTTPException(status_code=403, detail="Missing required scope")

    context = await authorize_project(
        db, user, body.organization_id, body.project_id, "run:create"
    )
    canonical = body.model_dump(mode="json")
    fingerprint = _fingerprint(canonical)
    existing = (
        await db.execute(
            select(TestRun).where(
                TestRun.project_id == context.project.id,
                TestRun.idempotency_key == idempotency_key,
            )
        )
    ).scalars().first()
    if existing is not None:
        if (existing.spec_json or {}).get("request_fingerprint") != fingerprint:
            raise HTTPException(status_code=409, detail="IDEMPOTENCY_CONFLICT")
        return _run_response(
            existing, True, getattr(request.state, "request_id", str(uuid.uuid4()))
        )

    # Phase 1 is admission-only: persist the request record, but DO NOT create
    # a RunAttempt or DispatchOutbox. The production dispatcher must have no
    # work item to claim, and SandboxExecutor cannot be invoked by this route.
    spec = {
        "source": canonical["source"],
        "profile": canonical["profile"],
        "policy": canonical["policy"],
        "runner_pool": body.runner_pool,
        "request_fingerprint": fingerprint,
    }
    run = TestRun(
        id=str(uuid.uuid4()),
        project_id=context.project.id,
        goal="smoke",
        status="queued",
        spec_json=spec,
        idempotency_key=idempotency_key,
    )
    db.add(run)
    try:
        await db.commit()
    except IntegrityError:
        # A concurrent request may win the unique (project_id, idempotency_key)
        # constraint after our preflight lookup. Rollback clears transaction-
        # local PostgreSQL GUCs, so restore identity and re-authorize the tenant
        # before reading the winning row.
        await db.rollback()
        await set_user_context(db, user_id)
        user = await db.get(User, user_id)
        if user is None:
            raise HTTPException(status_code=401, detail="Authenticated user no longer exists")
        context = await authorize_project(
            db, user, body.organization_id, body.project_id, "run:create"
        )
        existing = (
            await db.execute(
                select(TestRun).where(
                    TestRun.project_id == context.project.id,
                    TestRun.idempotency_key == idempotency_key,
                )
            )
        ).scalars().first()
        if existing is None:
            raise
        if (existing.spec_json or {}).get("request_fingerprint") != fingerprint:
            raise HTTPException(status_code=409, detail="IDEMPOTENCY_CONFLICT")
        return _run_response(
            existing, True, getattr(request.state, "request_id", str(uuid.uuid4()))
        )

    return _run_response(
        run, False, getattr(request.state, "request_id", str(uuid.uuid4()))
    )


@router.get("/runs/{run_id}")
async def get_run(
    run_id: str,
    organization_id: str,
    project_id: str,
    authorization: Optional[str] = Header(None),
    db: AsyncSession = Depends(get_db),
):
    token, user = await verify_bearer_token(authorization, db)
    if "workflo:runs:read" not in (token.scopes or []):
        raise HTTPException(status_code=403, detail="Missing required scope")
    context = await authorize_project(db, user, organization_id, project_id, "run:read")
    run = (
        await db.execute(
            select(TestRun).where(
                TestRun.id == run_id, TestRun.project_id == context.project.id
            )
        )
    ).scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    spec = run.spec_json if isinstance(run.spec_json, dict) else {}
    return {
        "run_id": run.id,
        "project_id": run.project_id,
        "status": run.status,
        "source": spec.get("source"),
        "summary": run.summary_json,
    }
