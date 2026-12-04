"""M1 user and operator authorization and the routes backed by that policy."""

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import utc_now, verify_access_token, verify_token
from app.db.database import get_db
from app.db.models import NativeOAuthGrant, OAuthToken, Project, TestRun, User
from app.services.native_oauth import NATIVE_AUDIENCE, NATIVE_CLIENT, OPERATOR_SCOPE, is_personal_owner, personal_project


router = APIRouter(prefix="/v2", tags=["M1 authorization"])
Database = Annotated[AsyncSession, Depends(get_db)]


class M1AuthorizationError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code


async def authorization_error(request: Request, exc: M1AuthorizationError) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if exc.status == 401 else None
    return JSONResponse(status_code=exc.status, headers=headers, content={"error": {
        "code": exc.code,
        "message": str(exc),
        "retryable": exc.status == 503,
        "correlation_id": request.state.request_id,
    }})


def unauthenticated() -> M1AuthorizationError:
    return M1AuthorizationError(401, "UNAUTHENTICATED", "A valid M1 device access token is required.")


def hidden_resource() -> M1AuthorizationError:
    return M1AuthorizationError(404, "RESOURCE_NOT_FOUND", "Resource not found.")


def unavailable() -> M1AuthorizationError:
    return M1AuthorizationError(503, "SERVICE_UNAVAILABLE", "The M1 service for this operation is unavailable.")


@dataclass(frozen=True)
class Principal:
    user: User
    project: Project
    scopes: frozenset[str]
    expires_at: datetime


async def authenticate(request: Request, db: Database) -> Principal:
    headers = request.headers.getlist("Authorization")
    if len(headers) != 1:
        raise unauthenticated()
    scheme, _, raw = headers[0].partition(" ")
    if scheme.lower() != "bearer" or not raw or len(raw) > 4096:
        raise unauthenticated()
    claims = verify_access_token(raw)
    if (
        not claims or claims.get("iss") != "cortex-control-plane"
        or claims.get("aud") != NATIVE_AUDIENCE or claims.get("client_id") != NATIVE_CLIENT
        or not isinstance(claims.get("jti"), str)
        or not isinstance(claims.get("scopes"), list)
        or not all(isinstance(scope, str) for scope in claims["scopes"])
    ):
        raise unauthenticated()
    token = await db.scalar(select(OAuthToken).join(NativeOAuthGrant).where(
        OAuthToken.id == claims["jti"], OAuthToken.client_id == NATIVE_CLIENT,
        OAuthToken.revoked_at.is_(None), OAuthToken.access_token_expires_at > utc_now(),
    ))
    if (
        not token or token.user_id != claims.get("sub")
        or token.organization_id != claims.get("organization_id")
        or token.workspace_id != claims.get("workspace_id")
        or not verify_token(raw, token.access_token_hash)
    ):
        raise unauthenticated()
    user = await db.get(User, token.user_id)
    if not user or user.project_id != token.workspace_id or user.org_id != token.organization_id:
        raise unauthenticated()
    project = await personal_project(db, user)
    if not project:
        raise unauthenticated()
    expires_at = min(
        token.access_token_expires_at.replace(tzinfo=timezone.utc),
        datetime.fromtimestamp(claims["exp"], timezone.utc),
    )
    return Principal(user, project, frozenset(claims["scopes"]).intersection(token.scopes), expires_at)


def require(*scopes: str, operator: bool = False):
    async def authorize(principal: Annotated[Principal, Depends(authenticate)], db: Database) -> Principal:
        if not principal.scopes.issuperset(scopes) or (
            operator and not await is_personal_owner(db, principal.user, principal.project)
        ):
            raise M1AuthorizationError(403, "FORBIDDEN", "The token lacks authority for this operation.")
        return principal

    return Depends(authorize)


ProjectReader = Annotated[Principal, require("workflo:projects:read")]
RunWriter = Annotated[Principal, require("workflo:runs:create")]
RunReader = Annotated[Principal, require("workflo:runs:read")]
ReceiptReader = Annotated[Principal, require("workflo:receipts:read")]
EvidenceReader = Annotated[Principal, require("workflo:runs:read", "workflo:receipts:read")]
Operator = Annotated[Principal, require(OPERATOR_SCOPE, operator=True)]


@router.get("/me")
async def me(principal: ProjectReader):
    return {
        "user_id": principal.user.id,
        "display_name": principal.user.email,
        "project": {"project_id": principal.project.id, "name": principal.project.name},
        "scopes": sorted(principal.scopes),
        "token_expires_at": principal.expires_at.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
    }


@router.get("/projects")
async def projects(principal: ProjectReader, db: Database):
    if not await is_personal_owner(db, principal.user, principal.project):
        raise M1AuthorizationError(403, "FORBIDDEN", "Personal project ownership is required.")
    return {"items": [{"project_id": principal.project.id, "name": principal.project.name, "role": "owner"}], "next_cursor": None}


async def check_requested_project(request: Request, principal: Principal) -> None:
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 64 * 1024:
            raise M1AuthorizationError(413, "PAYLOAD_TOO_LARGE", "The request body is too large.")
        body.extend(chunk)
    try:
        payload = json.loads(body)
    except ValueError:
        raise M1AuthorizationError(400, "INVALID_REQUEST", "A JSON project request is required.") from None
    if not isinstance(payload, dict) or not isinstance(payload.get("project_id"), str):
        raise M1AuthorizationError(400, "INVALID_REQUEST", "A project ID is required.")
    if payload["project_id"] != principal.project.id:
        raise hidden_resource()


async def check_run_project(run_id: str, principal: Principal, db: AsyncSession) -> None:
    run = await db.scalar(select(TestRun.id).where(
        TestRun.id == run_id, TestRun.project_id == principal.project.id,
    ))
    if run is None:
        raise hidden_resource()


# Resource handlers use these authorization checks before returning unavailable.
# The current dispatcher and receipt store implement the compatibility path.


@router.post("/runs")
async def create_run(request: Request, principal: RunWriter):
    await check_requested_project(request, principal)
    raise unavailable()


@router.get("/runs/{run_id}")
async def get_run(run_id: str, principal: RunReader, db: Database):
    await check_run_project(run_id, principal, db)
    raise unavailable()


@router.post("/runs/{run_id}/cancel")
async def cancel_run(run_id: str, principal: RunWriter, db: Database):
    await check_run_project(run_id, principal, db)
    raise unavailable()


@router.get("/runs/{run_id}/receipt")
async def get_receipt(run_id: str, principal: ReceiptReader, db: Database):
    await check_run_project(run_id, principal, db)
    raise unavailable()


@router.get("/runs/{run_id}/evidence")
async def get_evidence(run_id: str, principal: EvidenceReader, db: Database):
    await check_run_project(run_id, principal, db)
    raise unavailable()


@router.post("/runner-enrollments")
async def create_enrollment(request: Request, principal: Operator):
    await check_requested_project(request, principal)
    raise unavailable()


@router.get("/runner-enrollments")
async def list_enrollments(principal: Operator):
    raise unavailable()


@router.delete("/runner-enrollments/{id}")
async def delete_enrollment(id: str, principal: Operator):
    raise unavailable()


@router.post("/runners/{id}/revoke")
async def revoke_runner(id: str, principal: Operator):
    raise unavailable()
