"""M1 user and operator authorization and the routes backed by that policy."""

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.crypto import utc_now, verify_access_token, verify_token
from app.core.rate_limit import check_credential_rate_limit
from app.db.database import get_db
from app.db.models import M1DispatchIntent, M1Run, M1RunAttempt, M1WorkerProgress, NativeOAuthGrant, OAuthToken, Project, User
from app.services import m1_admission, m1_publications, m1_runner_claims
from app.services.native_oauth import NATIVE_AUDIENCE, NATIVE_CLIENT, OPERATOR_SCOPE, is_personal_owner, personal_project
from workflo_schema.contracts.m1_lease import CLAIM_PATH, WorkerCompletionRequest, WorkerHeartbeat


router = APIRouter(prefix="/v2", tags=["M1 authorization"])
Database = Annotated[AsyncSession, Depends(get_db)]


class M1AuthorizationError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code


async def authorization_error(request: Request, exc: M1AuthorizationError) -> JSONResponse:
    scheme = "Runner" if request.url.path == CLAIM_PATH or request.url.path.startswith("/v2/attempts/") else "Bearer"
    headers = {"WWW-Authenticate": scheme} if exc.status == 401 else None
    return JSONResponse(status_code=exc.status, headers=headers, content={"error": {
        "code": exc.code,
        "message": str(exc),
        "retryable": exc.status in {429, 503} or exc.code == "RUNNER_INELIGIBLE",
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


async def bounded_body(request: Request) -> bytes:
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 64 * 1024:
            raise M1AuthorizationError(413, "PAYLOAD_TOO_LARGE", "The request body is too large.")
        body.extend(chunk)
    return bytes(body)


async def check_requested_project(request: Request, principal: Principal) -> dict:
    body = await bounded_body(request)
    try:
        payload = json.loads(body)
    except ValueError:
        raise M1AuthorizationError(400, "INVALID_REQUEST", "A JSON project request is required.") from None
    if not isinstance(payload, dict) or not isinstance(payload.get("project_id"), str):
        raise M1AuthorizationError(400, "INVALID_REQUEST", "A project ID is required.")
    if payload["project_id"] != principal.project.id:
        raise hidden_resource()
    return payload


async def check_run_project(run_id: str, principal: Principal, db: AsyncSession) -> M1Run:
    try:
        await m1_admission.require_store(db)
    except m1_admission.AdmissionRejected as exc:
        raise M1AuthorizationError(exc.status, exc.code, str(exc)) from None
    run = await db.scalar(select(M1Run).where(
        M1Run.id == run_id, M1Run.project_id == principal.project.id,
    ))
    if run is None:
        raise hidden_resource()
    return run


@router.post("/runs", status_code=201)
async def create_run(request: Request, principal: RunWriter, db: Database):
    payload = await check_requested_project(request, principal)
    keys = request.headers.getlist("Idempotency-Key")
    if not keys:
        raise M1AuthorizationError(428, "IDEMPOTENCY_KEY_REQUIRED", "An idempotency key is required.")
    if len(keys) != 1 or not m1_admission.KEY_PATTERN.fullmatch(keys[0]):
        raise M1AuthorizationError(400, "INVALID_REQUEST", "The idempotency key is invalid.")
    if "schema_version" in payload and payload["schema_version"] != "2":
        raise M1AuthorizationError(400, "SCHEMA_VERSION_UNSUPPORTED", "Unsupported run schema version.")
    try:
        submission = m1_admission.RunAdmissionRequest.model_validate(payload)
    except ValidationError as exc:
        if any(error["loc"] == ("source", "commit") for error in exc.errors(include_input=False)):
            raise M1AuthorizationError(400, "INVALID_COMMIT_ID", "A full lowercase Git commit SHA is required.") from None
        raise M1AuthorizationError(400, "INVALID_REQUEST", "The strict run request is invalid.") from None
    try:
        output, replayed = await m1_admission.admit(
            db, submission, project_id=principal.project.id, org_id=principal.project.org_id,
            actor_id=principal.user.id, key=keys[0], authority=request.app.state.strict_admission_authority,
        )
    except m1_admission.AdmissionRejected as exc:
        raise M1AuthorizationError(exc.status, exc.code, str(exc)) from None
    output["correlation_id"] = request.state.request_id
    if replayed:
        return JSONResponse(status_code=200, content=output, headers={"Idempotent-Replay": "true"})
    return output


async def run_publication(db: AsyncSession, run: M1Run, progress: M1WorkerProgress | None,
                          request: Request, principal: Principal):
    return await m1_publications.published_receipt(
        db, run, progress, organization_id=principal.project.org_id,
        directory=settings.m1_receipt_publication_dir, trust_key_path=settings.m1_receipt_public_key_path,
        runner_trust=request.app.state.m1_trust, observer_key_path=settings.m1_evidence_observer_key_path,
    )


@router.get("/runs/{run_id}")
async def get_run(run_id: str, request: Request, principal: RunReader, db: Database):
    run = await check_run_project(run_id, principal, db)
    attempts = (await db.execute(select(M1RunAttempt, M1DispatchIntent.runner_id).outerjoin(
        M1DispatchIntent, (M1DispatchIntent.attempt_id == M1RunAttempt.id)
        & (M1DispatchIntent.project_id == M1RunAttempt.project_id),
    ).where(M1RunAttempt.run_id == run.id, M1RunAttempt.project_id == run.project_id)
        .order_by(M1RunAttempt.number))).all()
    if not attempts:
        raise unavailable()
    progress = await m1_publications.latest_worker_report(db, run)
    try:
        publication = await run_publication(db, run, progress, request, principal)
    except m1_admission.AdmissionRejected:
        publication = None
    return {
        "run_id": run.id, "state": attempts[-1][0].state, "cancel_requested": False,
        "attempts": [{"attempt_id": attempt.id, "number": attempt.number, "state": attempt.state,
                      "runner_id": runner_id, "sandbox_id": None, "started_at": None}
                     for attempt, runner_id in attempts],
        "outcome": publication.payload.outcome.model_dump(mode="json") if publication else None,
        "source": run.request_json["source"],
        "policy_digest": run.request_json["policy"]["digest"], "receipt_available": publication is not None,
        "updated_at": m1_admission.timestamp(progress.submitted_at if progress else run.created_at),
        "worker_completion_status": "recorded" if progress else None,
    }


@router.post("/runs/{run_id}/cancel")
async def cancel_run(run_id: str, principal: RunWriter, db: Database):
    await check_run_project(run_id, principal, db)
    raise unavailable()


@router.get("/runs/{run_id}/receipt")
async def get_receipt(run_id: str, request: Request, principal: ReceiptReader, db: Database):
    run = await check_run_project(run_id, principal, db)
    progress = await m1_publications.latest_worker_report(db, run)
    try:
        publication = await run_publication(db, run, progress, request, principal)
    except m1_admission.AdmissionRejected as exc:
        raise M1AuthorizationError(exc.status, exc.code, str(exc)) from None
    if publication is None:
        raise hidden_resource()
    return Response(publication.body, media_type=m1_publications.MEDIA_TYPE, headers={"Cache-Control": "no-store"})


@router.get("/runs/{run_id}/evidence")
async def get_evidence(run_id: str, principal: EvidenceReader, db: Database):
    run = await check_run_project(run_id, principal, db)
    progress = await m1_publications.latest_worker_report(db, run)
    if progress is None:
        raise hidden_resource()
    return JSONResponse(m1_publications.evidence_view(run_id, progress), headers={"Cache-Control": "no-store"})


@router.get("/runs/{run_id}/evidence/worker-bundle")
async def get_worker_bundle(run_id: str, principal: EvidenceReader, db: Database):
    run = await check_run_project(run_id, principal, db)
    progress = await m1_publications.latest_worker_report(db, run)
    worker = m1_publications.worker_report(progress).evidence if progress else None
    if worker is None:
        raise hidden_resource()
    return Response(worker.canonical(), media_type="application/json", headers={"Cache-Control": "no-store"})


@router.get("/runs/{run_id}/evidence/bundle")
async def get_verified_bundle(run_id: str, request: Request, principal: EvidenceReader, db: Database):
    run = await check_run_project(run_id, principal, db)
    progress = await m1_publications.latest_worker_report(db, run)
    try:
        publication = await run_publication(db, run, progress, request, principal)
    except m1_admission.AdmissionRejected as exc:
        raise M1AuthorizationError(exc.status, exc.code, str(exc)) from None
    if publication is None or publication.evidence is None:
        raise hidden_resource()
    return Response(publication.evidence, media_type="application/json", headers={"Cache-Control": "no-store"})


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


def runner_credentials(request: Request):
    trust = request.app.state.m1_trust
    if trust is None:
        raise unavailable()
    headers = request.headers.getlist("Authorization")
    if len(headers) != 1:
        raise M1AuthorizationError(401, "UNAUTHENTICATED", "A valid signed runner request is required.")
    if request.url.query:
        raise M1AuthorizationError(400, "INVALID_REQUEST", "The runner request accepts no query parameters.")
    return trust, headers[0]


async def runner_rate_limit(request: Request) -> JSONResponse | None:
    allowed, retry_after = check_credential_rate_limit(request.client.host if request.client else "unknown", "m1-claim")
    if allowed:
        return None
    response = await authorization_error(request, M1AuthorizationError(429, "RATE_LIMITED", "Runner request rate limit exceeded."))
    response.headers["Retry-After"] = str(retry_after)
    return response


@router.post("/runner/claims", responses={204: {"description": "No work is claimable"}})
async def claim_strict_run(request: Request, db: Database):
    trust, header = runner_credentials(request)
    async for chunk in request.stream():
        if chunk:
            raise M1AuthorizationError(400, "INVALID_REQUEST", "The claim request accepts no body.")
    if limited := await runner_rate_limit(request):
        return limited
    try:
        result = await m1_runner_claims.claim(db, header, trust)
    except m1_admission.AdmissionRejected as exc:
        raise M1AuthorizationError(exc.status, exc.code, str(exc)) from None
    if result is None:
        return Response(status_code=204)
    return result


async def submit_worker_lease(request: Request, db: AsyncSession, attempt_id: str, model: type[WorkerHeartbeat]):
    trust, header = runner_credentials(request)
    if limited := await runner_rate_limit(request):
        return limited
    body = await bounded_body(request)
    try:
        payload = model.model_validate_json(body)
    except ValidationError:
        raise M1AuthorizationError(400, "INVALID_REQUEST", "Invalid worker lease payload.") from None
    try:
        return await m1_runner_claims.update_lease(
            db, header, trust, attempt_id=attempt_id, path=request.url.path, body=body, payload=payload,
        )
    except m1_admission.AdmissionRejected as exc:
        raise M1AuthorizationError(exc.status, exc.code, str(exc)) from None


@router.post("/attempts/{attempt_id}/heartbeat")
async def heartbeat(attempt_id: str, request: Request, db: Database):
    return await submit_worker_lease(request, db, attempt_id, WorkerHeartbeat)


@router.post("/attempts/{attempt_id}/complete")
async def complete_attempt(attempt_id: str, request: Request, db: Database):
    return await submit_worker_lease(request, db, attempt_id, WorkerCompletionRequest)
