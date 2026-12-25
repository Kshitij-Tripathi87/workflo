"""ORM models for the Tenant Shield Control Plane."""

import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    String, Integer, BigInteger, Float, Text, DateTime, ForeignKey, JSON, Boolean,
    UniqueConstraint, CheckConstraint, ForeignKeyConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID as PGUUID

from workflo_schema.contracts import LifecycleState

from app.db.base import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    # Naive UTC — see app.core.crypto.utc_now for why (SQLite round-trip).
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    plan_tier: Mapped[str] = mapped_column(String(50), default="free")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    projects: Mapped[list["Project"]] = relationship(back_populates="org", cascade="all, delete-orphan")
    users: Mapped[list["User"]] = relationship(back_populates="org")


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    config_json: Mapped[dict] = mapped_column(JSON, default=dict)

    org: Mapped["Organization"] = relationship(back_populates="projects")
    api_keys: Mapped[list["ApiKey"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    devices: Mapped[list["Device"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    runs: Mapped[list["TestRun"]] = relationship(back_populates="project", cascade="all, delete-orphan")

    # Migration 20261212_002 creates this key in PostgreSQL after
    # create_all; SQLite needs it in metadata for the composite usage FK.
    __table_args__ = (
        UniqueConstraint("org_id", "id", name="projects_org_identity").ddl_if(
            dialect="sqlite"
        ),
    )


class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    key_hash: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    label: Mapped[str] = mapped_column(String(255), default="")
    scopes: Mapped[dict] = mapped_column(JSON, default=list)
    last_used: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    project: Mapped["Project"] = relationship(back_populates="api_keys")


class Device(Base):
    """A registered device (e.g. a CI runner / developer machine) that runs
    sandboxed test runs on behalf of a project.

    The demo-token flow (POST /v1/auth/demo-token) registers a device
    bound to the demo project. Real OAuth device flows are on the
    roadmap; this model is the frozen skeleton the future flow fills in.
    """

    __tablename__ = "devices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(255), default="")
    token_hash: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    project: Mapped["Project"] = relationship(back_populates="devices")


class TestRun(Base):
    __tablename__ = "test_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    goal: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="queued")
    spec_json: Mapped[dict] = mapped_column(JSON, default=dict)
    summary_json: Mapped[dict] = mapped_column(JSON, default=dict)
    logs: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Run-creation idempotency (brief §9): a client-supplied key makes a
    # retried POST return the original run instead of creating a duplicate.
    # Absent keys are generated server-side in development; production
    # requires the client key (startup guard).
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)

    project: Mapped["Project"] = relationship(back_populates="runs")
    results: Mapped[list["TestResultRecord"]] = relationship(back_populates="run", cascade="all, delete-orphan")
    artifacts: Mapped[list["Artifact"]] = relationship(back_populates="run", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("project_id", "idempotency_key", name="uq_runs_project_idempotency"),
    )


class TestResultRecord(Base):
    __tablename__ = "test_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("test_runs.id", ondelete="CASCADE"))
    nodeid: Mapped[str] = mapped_column(String(512), nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False)
    duration: Mapped[float] = mapped_column(Float, default=0.0)
    markers: Mapped[dict] = mapped_column(JSON, default=list)
    soc2_controls: Mapped[dict] = mapped_column(JSON, default=list)
    assertion: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    run: Mapped["TestRun"] = relationship(back_populates="results")


class Artifact(Base):
    __tablename__ = "artifacts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("test_runs.id", ondelete="CASCADE"))
    type: Mapped[str] = mapped_column(String(50), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)

    run: Mapped["TestRun"] = relationship(back_populates="artifacts")


class DeviceCode(Base):
    """OAuth 2.0 Device Authorization Grant (RFC 8628) — device code.

    Created when a CLI requests a device code. The user authorizes it via
    the verification URI, then the CLI polls /device/token to exchange the
    device_code for tokens. ``user_id`` is bound at approval time (POST
    /device, which requires an authenticated browser session) — the device
    code carries no identity before then.
    """

    __tablename__ = "device_codes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    device_code: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    user_code: Mapped[str] = mapped_column(String(16), nullable=False, unique=True)
    client_id: Mapped[str] = mapped_column(String(100), nullable=False)
    scopes: Mapped[list[str]] = mapped_column(JSON, default=list)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    authorized_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    token_id: Mapped[str | None] = mapped_column(String(36), nullable=True)  # FK to OAuthToken after auth
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    user: Mapped["User | None"] = relationship(back_populates="device_codes")


class OAuthToken(Base):
    """OAuth access/refresh token pair for a user+client combination."""

    __tablename__ = "oauth_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    client_id: Mapped[str] = mapped_column(String(100), nullable=False)
    organization_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    workspace_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    scopes: Mapped[list[str]] = mapped_column(JSON, default=list)
    access_token_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    refresh_token_hash: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    access_token_expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    refresh_token_expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    user: Mapped["User"] = relationship(back_populates="oauth_tokens")

    token_format_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    access_digest: Mapped[str | None] = mapped_column(String(64))
    refresh_digest: Mapped[str | None] = mapped_column(String(64))
    lookup_version: Mapped[int | None] = mapped_column(Integer)
    family_id: Mapped[str | None] = mapped_column(String(36))
    refresh_revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
    refresh_consumed_at: Mapped[datetime | None] = mapped_column(DateTime)

    __table_args__ = ()


class ProvisionedKey(Base):
    """A registered Ed25519 public key for receipt provenance.

    When a CLI user runs `workflo keygen --provision`, their local keypair
    stays on their device; only the public key is sent to Cortex. The
    private key signs receipts locally. The `key_id` is embedded in the
    receipt, so verifiers can fetch the public key from this table to
    verify the signature AND check that the key was provisioned by a
    known, authenticated device/user.

    This enables the authenticity/provenance guarantee: a receipt signed
    by a key registered to a specific device + user + org is traceable,
    not just internally consistent.
    """

    __tablename__ = "provisioned_keys"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    public_key: Mapped[str] = mapped_column(String(2048), nullable=False)  # PEM-encoded
    fingerprint: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)  # SHA-256 hex
    device_id: Mapped[str] = mapped_column(String(128), nullable=False)  # unique per device
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    organization_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    provisioned_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | revoked

    user: Mapped["User"] = relationship(back_populates="provisioned_keys")

    __table_args__ = (
        # One key per (device, fingerprint) — prevents double-registration
        {"sqlite_autoincrement": False},
    )


class OrgDataKey(Base):
    """Per-organization Data Encryption Key (DEK), wrapped by the master KEK.

    SOC 2 CC6.7/CC6.8 envelope encryption: credential columns (API key
    hashes, OAuth token hashes, password hashes) are AES-256-GCM encrypted
    under the owning org's DEK; the DEK itself is wrapped by the deployment
    KEK (KMS/HSM in production, master_kek_hex in dev). The DEK is stored
    ONLY wrapped — never in plaintext — so a database dump alone cannot
    be used to brute-force credential hashes.

    Rotation: incrementing ``key_version``; ciphertext fields carry the
    version tag (``wfenc1:v{n}:...``) so old rows stay readable under a
    retired DEK until re-encrypted.
    """

    __tablename__ = "org_data_keys"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    key_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    wrapped_dek: Mapped[str] = mapped_column(String(1024), nullable=False)  # b64(nonce):b64(ct)
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | retired
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    retired_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AuditEvent(Base):
    """Immutable audit-trail event (SOC 2 CC7.2/CC7.3).

    One row per security-relevant action: run creation, auth attempts,
    key lifecycle events, provisioning/revocation. Written via a DEDICATED
    session (audit_service) so the event survives even when the request's
    own transaction rolls back (e.g. failed login — the denial itself must
    be auditable).

    Append-only by convention: no UPDATE/DELETE path exists in the API
    surface — events are the system of record for "who did what, when".
    """

    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)
    actor_type: Mapped[str] = mapped_column(String(20), nullable=False)  # "user" | "api_key" | "system"
    actor_id: Mapped[str | None] = mapped_column(String(36), nullable=True)  # user.id or api_key.id
    organization_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False, index=True)  # "run.create" etc.
    resource_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    resource_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)  # "success" | "denied" | "error"
    detail_json: Mapped[dict] = mapped_column(JSON, default=dict)  # bounded metadata, NEVER secrets
    request_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    client_ip: Mapped[str | None] = mapped_column(String(45), nullable=True)


class User(Base):
    """A registered user account with email + password hash.

    Linked to an Organization. Owns OAuth tokens and provisioned keys.
    ``project_id`` is the user's own default workspace (created at signup) —
    per-user project ownership, so users never share a workspace.
    """

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(128), nullable=False)  # argon2id hash
    org_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"))
    project_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("projects.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    org: Mapped["Organization | None"] = relationship(back_populates="users")
    project: Mapped["Project | None"] = relationship()
    oauth_tokens: Mapped[list["OAuthToken"]] = relationship(back_populates="user")
    provisioned_keys: Mapped[list["ProvisionedKey"]] = relationship(back_populates="user")
    device_codes: Mapped[list["DeviceCode"]] = relationship(back_populates="user")


class RunAttempt(Base):
    """One actual attempt to execute a run (brief §8 run identity).

    A ``TestRun`` is the user's request; a ``RunAttempt`` is one real
    execution with its own sandbox identity. A retry is a NEW attempt with
    a NEW sandbox — never a resume of a possibly-compromised one. State
    values use the frozen lifecycle names (workflo_schema.contracts,
    ADR-0017); full state-machine transitions land with the durable
    orchestrator, this table records the attempt identity and lease now.

    Tenant-scoped like ``test_runs`` (project_id is denormalized so the
    RLS policy mirrors tenant_isolation_test_runs).
    """

    __tablename__ = "run_attempts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("test_runs.id", ondelete="CASCADE"), index=True
    )
    project_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    # Canonical lifecycle name, not the legacy TestRun.status wire shape.
    state: Mapped[str] = mapped_column(
        String(40), nullable=False, default=LifecycleState.PROVISIONING.value
    )
    sandbox_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    worker_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # Worker lease/heartbeat (brief §8): a claimed attempt whose lease
    # expires is recoverable by another worker; heartbeats extend it.
    lease_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Terminal execution status (frozen ExecutionStatus value) once done.
    execution_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    cancelled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class DispatchOutbox(Base):
    """Transactional outbox for run dispatch intent (brief §8, ADR-006).

    The row is inserted in the SAME transaction as the run + attempt, so a
    crash between "run admitted" and "worker dispatched" is impossible:
    either both exist or neither does. A dispatcher claims rows with a
    time-bounded lease; a claimed row whose lease expires becomes claimable
    again (worker loss recovery). Retries are classified: only transient
    infrastructure failures re-dispatch (as a NEW attempt); everything else
    terminates the outbox row.

    Internal infrastructure table — not tenant-facing, no RLS policy: the
    dispatcher runs without tenant context by design, and no customer API
    reads or writes this table. ``project_id`` is denormalized for
    attribution and a future scoped internal view.
    """

    __tablename__ = "dispatch_outbox"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("test_runs.id", ondelete="CASCADE"), index=True
    )
    attempt_id: Mapped[str] = mapped_column(
        ForeignKey("run_attempts.id", ondelete="CASCADE"), index=True
    )
    project_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False, default="run.dispatch")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    # pending -> claimed -> done | failed (terminal)
    #                |-> pending (lease expired or classified retry)
    # pending -> cancelled (cancellation before execution)
    state: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", index=True)
    claimed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    claimed_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    attempts_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    available_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class AgentMission(Base):
    """One deterministic agent mission attached to an admitted run attempt.

    The mission snapshot is immutable; only the lifecycle status, bounded
    usage/report and evidence metadata are finalized once. The parent run's
    execution/QA/trust/receipt dimensions are never written here.
    """

    __tablename__ = "agent_missions"
    __table_args__ = (UniqueConstraint("project_id", "idempotency_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    run_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    attempt_id: Mapped[str] = mapped_column(String(36), nullable=False)
    mission_type: Mapped[str] = mapped_column(String(64), nullable=False)
    profile_id: Mapped[str] = mapped_column(String(64), nullable=False)
    profile_version: Mapped[str] = mapped_column(String(32), nullable=False)
    profile_digest: Mapped[str] = mapped_column(String(80), nullable=False)
    registry_digest: Mapped[str] = mapped_column(String(80), nullable=False)
    plan_digest: Mapped[str] = mapped_column(String(80), nullable=False)
    policy_digest: Mapped[str] = mapped_column(String(80), nullable=False)
    source_commit: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    failure_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    budget_json: Mapped[dict] = mapped_column(JSON, default=dict)
    usage_json: Mapped[dict] = mapped_column(JSON, default=dict)
    report_json: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence_artifact_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    evidence_digest: Mapped[str | None] = mapped_column(String(80), nullable=True)
    evidence_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    evidence_media_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    evidence_classification: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_by: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class AgentMissionTask(Base):
    """Deterministic task state for one mission (Day 3: exactly one task)."""

    __tablename__ = "agent_mission_tasks"
    __table_args__ = (UniqueConstraint("mission_id", "task_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    mission_id: Mapped[str] = mapped_column(
        ForeignKey("agent_missions.id", ondelete="CASCADE"), index=True
    )
    project_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    task_id: Mapped[str] = mapped_column(String(64), nullable=False)
    task_type: Mapped[str] = mapped_column(String(64), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    profile_id: Mapped[str] = mapped_column(String(64), nullable=False)
    profile_version: Mapped[str] = mapped_column(String(32), nullable=False)
    profile_digest: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    failure_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    budget_json: Mapped[dict] = mapped_column(JSON, default=dict)
    usage_json: Mapped[dict] = mapped_column(JSON, default=dict)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AgentActivity(Base):
    """Append-only, bounded agent action/activity record.

    Summaries only: never raw prompts, chain-of-thought, secrets or raw
    tool output. UPDATE and DELETE are denied by policy in PostgreSQL.
    """

    __tablename__ = "agent_activity"
    __table_args__ = (UniqueConstraint("mission_id", "seq"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    mission_id: Mapped[str] = mapped_column(
        ForeignKey("agent_missions.id", ondelete="CASCADE"), index=True
    )
    org_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    run_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    attempt_id: Mapped[str] = mapped_column(String(36), nullable=False)
    task_id: Mapped[str] = mapped_column(String(64), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    tool_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    allowed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    denial_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    request_digest: Mapped[str | None] = mapped_column(String(80), nullable=True)
    output_digest: Mapped[str | None] = mapped_column(String(80), nullable=True)
    summary: Mapped[str] = mapped_column(String(500), nullable=False)
    digest: Mapped[str] = mapped_column(String(80), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=_now)



class InferenceBudgetAccount(Base):
    """Organization-wide monthly inference budget with atomic reservations.

    A row is the serialization point for every inference request in one
    organization and UTC month. Reservations count against the quota before
    an upstream call begins; settlement releases the reservation and charges
    provider usage (or the conservative reservation when usage is unavailable).
    """

    __tablename__ = "inference_budget_accounts"
    __table_args__ = (
        UniqueConstraint("org_id", "period_key", name="uq_inference_budget_org_period"),
        CheckConstraint("token_limit >= 0", name="ck_inference_budget_token_limit"),
        CheckConstraint("request_limit >= 0", name="ck_inference_budget_request_limit"),
        CheckConstraint("tokens_used >= 0", name="ck_inference_budget_tokens_used"),
        CheckConstraint("tokens_reserved >= 0", name="ck_inference_budget_tokens_reserved"),
        CheckConstraint("requests_used >= 0", name="ck_inference_budget_requests_used"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    period_key: Mapped[str] = mapped_column(String(7), nullable=False)
    token_limit: Mapped[int] = mapped_column(BigInteger, nullable=False)
    request_limit: Mapped[int] = mapped_column(Integer, nullable=False)
    tokens_used: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    limit_nusd: Mapped[int | None] = mapped_column(BigInteger)
    reserved_nusd: Mapped[int] = mapped_column(BigInteger, default=0)
    charged_nusd: Mapped[int] = mapped_column(BigInteger, default=0)
    tokens_reserved: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    requests_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class InferenceUsageEvent(Base):
    """One durable inference reservation/settlement record.

    A reservation is persisted before provider dispatch. If the API process
    crashes before settlement, the reservation remains charged against the
    available budget; it is never silently refunded by timeout or restart.
    """

    __tablename__ = "inference_usage_events"
    __table_args__ = (
        CheckConstraint("reserved_tokens >= 0", name="ck_inference_usage_reserved"),
        CheckConstraint("charged_tokens >= 0", name="ck_inference_usage_charged"),
        CheckConstraint(
            "input_tokens IS NULL OR input_tokens >= 0",
            name="ck_inference_usage_input_tokens",
        ),
        CheckConstraint(
            "output_tokens IS NULL OR output_tokens >= 0",
            name="ck_inference_usage_output_tokens",
        ),
        CheckConstraint(
            "status IN ('reserved', 'settled', 'estimated')",
            name="ck_inference_usage_status",
        ),
        # PostgreSQL migration 20261225_005 creates this after the
        # existing projects_org_identity migration; SQLite creates it from
        # metadata so local tests enforce the same relationship.
        ForeignKeyConstraint(
            ["org_id", "project_id"],
            ["projects.org_id", "projects.id"],
            name="fk_inference_usage_org_project",
            ondelete="CASCADE",
        ).ddl_if(dialect="sqlite"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    request_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    account_id: Mapped[str] = mapped_column(
        ForeignKey("inference_budget_accounts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    org_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    period_key: Mapped[str] = mapped_column(String(7), nullable=False)
    pricing: Mapped[dict | None] = mapped_column(JSON)
    reserved_nusd: Mapped[int | None] = mapped_column(BigInteger)
    charged_nusd: Mapped[int | None] = mapped_column(BigInteger)
    session_id: Mapped[str] = mapped_column(String(128), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    reserved_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False)
    charged_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    input_tokens: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="reserved")
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    settled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
