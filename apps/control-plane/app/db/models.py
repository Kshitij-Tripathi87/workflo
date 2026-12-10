"""ORM models for the Tenant Shield Control Plane."""

import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    String, Integer, Float, Text, DateTime, ForeignKey, JSON, Boolean,
    UniqueConstraint, Index, text,
)
from sqlalchemy.event import listens_for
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

    # Index for token lookup by refresh token hash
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


class AgentIdentity(Base):
    """A registered autonomous agent identity within a project.

    The agent signs admission requests with its Ed25519 private key; the
    control plane holds ONLY the base64 public key (32 raw bytes). A
    revoked or expired identity cannot admit actions — revocation is
    checked at admission time, not just at issue time.
    """

    __tablename__ = "agent_identities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    key_id: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    public_key_ed25519: Mapped[str] = mapped_column(Text, nullable=False)  # base64, 32 raw bytes
    scopes: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")  # active | revoked
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class ActionContract(Base):
    """An approved allowlist of (operation, target scope) pairs for one agent.

    ``contract_digest`` is the SHA-256 of the canonical JSON of the contract
    fields, computed on insert so later drift is detectable in receipts.
    Only one approved version per (project_id, name) is enforced by the
    unique partial index below (SQLite + PostgreSQL compatible expression).
    """

    __tablename__ = "action_contracts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    agent_identity_id: Mapped[str] = mapped_column(
        ForeignKey("agent_identities.id", ondelete="CASCADE"), index=True
    )
    allowed_operations: Mapped[list] = mapped_column(JSON, default=list)  # e.g. ["deploy","rollback"]
    target_scope: Mapped[dict] = mapped_column(JSON, default=dict)  # e.g. {"namespace":"demo","cluster":"kind-demo"}
    require_qa_evidence: Mapped[bool] = mapped_column(Boolean, default=False)
    contract_digest: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")  # draft | approved
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    agent_identity: Mapped["AgentIdentity"] = relationship()

    __table_args__ = (
        UniqueConstraint(
            "project_id", "name", "version", name="uq_action_contracts_project_name_version"
        ),
    )


# Only one APPROVED version per (project_id, name): a partial unique index
# (declared outside __table_args__ so the SQL expression stays portable).
Index(
    "uq_action_contracts_one_approved",
    ActionContract.__table__.c.project_id,
    ActionContract.__table__.c.name,
    unique=True,
    sqlite_where=text("status = 'approved'"),
    postgresql_where=text("status = 'approved'"),
)


class Action(Base):
    """One admission-gated operation request from an agent.

    ``nonce`` + the (agent_identity_id, nonce) unique constraint is the
    replay defense: any second admission with the same nonce under a
    non-rejected first action is rejected as a replay. Rejected actions
    ARE persisted with a truthful reason — the audit trail shows denials,
    but a rejected row does not block a legitimate retry with a fresh
    nonce.
    """

    __tablename__ = "actions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    contract_id: Mapped[str | None] = mapped_column(
        ForeignKey("action_contracts.id", ondelete="SET NULL"), nullable=True
    )
    agent_identity_id: Mapped[str] = mapped_column(
        ForeignKey("agent_identities.id", ondelete="CASCADE"), index=True
    )
    operation: Mapped[str] = mapped_column(String(50), nullable=False)
    target_scope: Mapped[dict] = mapped_column(JSON, default=dict)
    params_digest: Mapped[str] = mapped_column(String(64), nullable=False)  # sha256 hex
    nonce: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="admitted")
    # admitted | executing | succeeded | failed | rejected
    admission_reason: Mapped[str] = mapped_column(Text, default="")
    execution_result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    contract: Mapped["ActionContract | None"] = relationship()
    agent_identity: Mapped["AgentIdentity"] = relationship()

    __table_args__ = ()


# Replay defense: at most one NON-REJECTED action per (agent, nonce).
# Rejected attempts are still persisted for audit (including replay
# rejections against an admitted first action), so the unique index is
# partial — an unconditional constraint would make the audit row for a
# replayed nonce uninsertable. Declared outside __table_args__ like the
# approved-contract index above.
Index(
    "uq_actions_agent_nonce_nonrejected",
    Action.__table__.c.agent_identity_id,
    Action.__table__.c.nonce,
    unique=True,
    sqlite_where=text("status != 'rejected'"),
    postgresql_where=text("status != 'rejected'"),
)


class Observation(Base):
    """One observer's report about a deployed action's effect.

    ``payload_digest`` is the SHA-256 of the canonical payload JSON so the
    reconciliation rule and the receipt can reference observations by
    digest without re-reading full payloads.
    """

    __tablename__ = "observations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    action_id: Mapped[str] = mapped_column(
        ForeignKey("actions.id", ondelete="CASCADE"), index=True
    )
    observer_id: Mapped[str] = mapped_column(String(128), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    payload_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Receipt(Base):
    """A signed, non-repudiable statement about one action's outcome.

    One receipt per action (unique). The signature is Ed25519 over the
    canonical JSON of ``statement``, made by the project signer key.
    """

    __tablename__ = "receipts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    action_id: Mapped[str] = mapped_column(
        ForeignKey("actions.id", ondelete="CASCADE"), unique=True
    )
    statement: Mapped[dict] = mapped_column(JSON, default=dict)
    signature: Mapped[str] = mapped_column(Text, nullable=False)  # hex
    key_id: Mapped[str] = mapped_column(String(128), nullable=False)
    algorithm: Mapped[str] = mapped_column(String(50), nullable=False, default="Ed25519")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class SignerKey(Base):
    """PROJECT SIGNER KEY — DEV/DEMO ONLY.

    WARNING: this table stores an Ed25519 PRIVATE key in base64 and must
    NEVER exist in a production deployment. Production custody is
    Vault/HSM per Master Plan §15.1; the dev in-memory/file key path here
    exists only so the demo slice can sign receipts end to end. The
    ``WORKFLO_SIGNER_DEV_KEYS=1`` env flag gates every write.
    """

    __tablename__ = "signer_keys"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), unique=True
    )
    private_key_b64: Mapped[str] = mapped_column(Text, nullable=False)
    key_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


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
