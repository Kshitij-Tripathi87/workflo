"""Strict M1 admission and its isolated transactional dispatch intent."""

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import re
from typing import Annotated, Literal, Protocol
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.crypto import utc_now
from app.db.models import AuditEvent, M1DispatchIntent, M1Run, M1RunAttempt
from workflo_schema.contracts import ExecutionPolicyBundleV1, LifecycleState, PolicyComponentId
from workflo_schema.contracts.canonical import digest_of


ResourceValue = Annotated[int, Field(gt=0, le=2**31 - 1)]
Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")]
Digest = Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")]
KEY_PATTERN = re.compile(r"[A-Za-z0-9._:-]{1,128}")
ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
DIGEST_PATTERN = re.compile(r"sha256:[0-9a-f]{64}")


class AdmissionModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class SourceSpec(AdmissionModel):
    provider: Literal["github"]
    repository: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}$")]
    clone_url: Annotated[str, Field(max_length=168)]
    requested_ref: Annotated[str, Field(min_length=1, max_length=255)] | None = None
    object_format: Literal["sha1"]
    commit: Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]

    @field_validator("commit")
    @classmethod
    def reject_zero_commit(cls, value: str) -> str:
        if value == "0" * 40:
            raise ValueError("zero commit is invalid")
        return value

    @model_validator(mode="after")
    def check_repository_url(self):
        repository_url = f"https://github.com/{self.repository}"
        if self.repository.split("/", 1)[1] in {".", ".."} or self.clone_url not in {repository_url, repository_url + ".git"}:
            raise ValueError("clone URL must identify the declared GitHub repository")
        return self


class ProfileRef(AdmissionModel):
    id: Identifier
    version: Identifier


class PolicyRef(AdmissionModel):
    id: Identifier
    digest: Digest


class RunnerSelector(AdmissionModel):
    runner_id: Identifier | None = None
    pool_id: Identifier | None = None

    @model_validator(mode="after")
    def one_selector(self):
        if (self.runner_id is None) == (self.pool_id is None):
            raise ValueError("choose one runner or pool")
        return self


class ResourceLimits(AdmissionModel):
    vcpu: ResourceValue
    memory_mib: ResourceValue
    disk_mib: ResourceValue
    timeout_seconds: ResourceValue


class Inference(AdmissionModel):
    mode: Literal["disabled"]


class RunAdmissionRequest(AdmissionModel):
    schema_version: Literal["2"]
    project_id: Identifier
    source: SourceSpec
    profile: ProfileRef
    policy: PolicyRef
    runner_selector: RunnerSelector
    resources: ResourceLimits
    inference: Inference
    queue_if_busy: bool = True


@dataclass(frozen=True)
class StrictApproval:
    project_id: str
    repository: str
    commit: str
    profile: ProfileRef
    policy_bundle: ExecutionPolicyBundleV1
    image_digest: str
    runner_id: str
    pool_id: str | None
    valid_until: datetime


class StrictAdmissionAuthority(Protocol):
    async def approve(self, db: AsyncSession, request: RunAdmissionRequest, *, actor_id: str) -> StrictApproval:
        """Verify trusted approval inputs; hold any scheduling lock until admission commits."""
        ...


class AdmissionRejected(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code


def unavailable() -> AdmissionRejected:
    return AdmissionRejected(503, "SERVICE_UNAVAILABLE", "Strict M1 admission is unavailable.")


async def require_store(db: AsyncSession, *, runner_claims: bool = False) -> None:
    if not settings.rls_enabled or db.bind is None or db.bind.dialect.name != "postgresql":
        raise unavailable()
    tables = ["m1_runs", "m1_run_attempts", "m1_dispatch_intents"]
    if runner_claims:
        tables.extend(["m1_runner_presence", "m1_runner_nonces", "m1_runner_leases", "m1_worker_progress"])
    protected = await db.scalar(text("""
        SELECT count(*) FROM pg_class c
        WHERE c.relnamespace = to_regnamespace(current_schema())
          AND c.relname::text = ANY(CAST(:tables AS text[]))
          AND c.relforcerowsecurity AND row_security_active(c.oid)
          AND pg_get_userbyid(c.relowner) <> current_user
          AND EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid = c.oid
                      AND p.polname = 'm1_project_isolation')
    """), {"tables": tables})
    if protected != len(tables):
        raise unavailable()


def verify_approval(request: RunAdmissionRequest, org_id: str, approval: StrictApproval) -> None:
    selector = request.runner_selector
    if (
        approval.project_id != request.project_id or approval.repository != request.source.repository
        or approval.commit != request.source.commit or approval.profile != request.profile
        or approval.policy_bundle.organization_id != org_id or approval.policy_bundle.bundle_id != request.policy.id
        or approval.policy_bundle.digest() != request.policy.digest
        or not DIGEST_PATTERN.fullmatch(approval.image_digest)
        or not ID_PATTERN.fullmatch(approval.runner_id)
        or (selector.runner_id is not None and approval.runner_id != selector.runner_id)
        or (selector.pool_id is not None and approval.pool_id != selector.pool_id)
        or approval.valid_until.tzinfo is None or approval.valid_until <= datetime.now(timezone.utc)
    ):
        raise AdmissionRejected(422, "POLICY_REJECTED", "Approval does not match the requested strict run.")
    policies = {component.component: component.payload for component in approval.policy_bundle.components}
    network = policies[PolicyComponentId.NETWORK]
    if network.get("default") != "deny" or network.get("allowed_destinations") not in ([], ()):
        raise AdmissionRejected(422, "POLICY_REJECTED", "The strict network policy must deny all destinations.")
    if policies[PolicyComponentId.MODEL].get("mode") != "disabled":
        raise AdmissionRejected(422, "POLICY_REJECTED", "Inference must be disabled for strict M1 admission.")
    resource_policy = policies[PolicyComponentId.RESOURCE]
    for resource, requested in request.resources.model_dump().items():
        maximum = resource_policy.get(resource)
        if type(maximum) is not int or requested > maximum:
            raise AdmissionRejected(422, "POLICY_REJECTED", "Request exceeds the approved resource limits.")


def timestamp(value: datetime) -> str:
    return value.replace(tzinfo=timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def admission_response(run: M1Run, attempt_id: str) -> dict:
    payload = run.request_json
    return {
        "run_id": run.id, "attempt_id": attempt_id, "project_id": run.project_id,
        "state": LifecycleState.ADMITTED.value,
        "source": {key: payload["source"][key] for key in ("repository", "commit")},
        "profile": {**payload["profile"], "image_digest": run.image_digest},
        "policy_digest": payload["policy"]["digest"], "idempotency_key_digest": run.key_digest,
        "created_at": timestamp(run.created_at),
    }


async def replay(db: AsyncSession, criteria: tuple, fingerprint: str) -> dict | None:
    existing = (await db.execute(select(M1Run, M1RunAttempt.id).join(
        M1RunAttempt, (M1RunAttempt.run_id == M1Run.id) & (M1RunAttempt.project_id == M1Run.project_id),
    ).where(*criteria, M1RunAttempt.number == 1))).one_or_none()
    if existing is None:
        return None
    run, attempt_id = existing
    if run.request_digest != fingerprint:
        raise AdmissionRejected(409, "IDEMPOTENCY_CONFLICT", "The idempotency key was used with a different request.")
    return admission_response(run, attempt_id)


async def admit(
    db: AsyncSession, request: RunAdmissionRequest, *, project_id: str, org_id: str,
    actor_id: str, key: str, authority: StrictAdmissionAuthority | None,
) -> tuple[dict, bool]:
    if request.project_id != project_id:
        raise AdmissionRejected(404, "RESOURCE_NOT_FOUND", "Resource not found.")
    await require_store(db)
    key_digest = "sha256:" + sha256(key.encode()).hexdigest()
    payload = request.model_dump(mode="json", exclude_none=True)
    fingerprint = digest_of(payload)
    # Serialize a scoped key before preflight can reserve runner capacity.
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:binding, 0))"), {
        "binding": digest_of([project_id, actor_id, key_digest]),
    })
    criteria = (M1Run.project_id == project_id, M1Run.requested_by == actor_id, M1Run.key_digest == key_digest)
    previous = await replay(db, criteria, fingerprint)
    if previous is not None:
        return previous, True
    if authority is None:
        raise unavailable()
    approval = await authority.approve(db, request, actor_id=actor_id)
    verify_approval(request, org_id, approval)

    now = utc_now()
    run = await db.scalar(insert(M1Run).values(
        id=f"run_{uuid4().hex}", project_id=project_id, requested_by=actor_id, key_digest=key_digest,
        request_digest=fingerprint, request_json=payload, policy_bundle=approval.policy_bundle.canonical_dump(),
        image_digest=approval.image_digest, created_at=now,
    ).on_conflict_do_nothing(constraint="uq_m1_run_idempotency").returning(M1Run))
    if run is None:
        previous = await replay(db, criteria, fingerprint)
        if previous is None:
            raise unavailable()
        return previous, True

    attempt = M1RunAttempt(
        id=f"att_{uuid4().hex}", run_id=run.id, project_id=project_id,
        number=1, state=LifecycleState.ADMITTED.value,
    )
    db.add(attempt)
    await db.flush()
    db.add(M1DispatchIntent(
        attempt_id=attempt.id, run_id=run.id, project_id=project_id,
        runner_id=approval.runner_id, created_at=now,
    ))
    db.add(AuditEvent(
        actor_type="user", actor_id=actor_id, organization_id=org_id, project_id=project_id,
        action="run.admitted", resource_type="m1_run", resource_id=run.id, outcome="success",
    ))
    response = admission_response(run, attempt.id)
    await db.commit()
    return response, False
