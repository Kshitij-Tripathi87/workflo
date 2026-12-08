"""PostgreSQL records for deployment assurance, under the existing project RLS."""
from datetime import datetime

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class DeploymentKey(Base):
    __tablename__ = "deployment_keys"
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id"), primary_key=True)
    identity_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    public_key_hex: Mapped[str] = mapped_column(String(64), unique=True)
    enrollment: Mapped[dict] = mapped_column(JSON)
    revoked: Mapped[bool] = mapped_column(default=False)

class DeploymentPolicy(Base):
    __tablename__ = "deployment_policies"
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id"), primary_key=True)
    contract_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    body: Mapped[dict] = mapped_column(JSON)
    revoked: Mapped[bool] = mapped_column(default=False)


class DeploymentObserverPresence(Base):
    __tablename__ = "deployment_observer_presence"
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id"), primary_key=True)
    contract_digest: Mapped[str] = mapped_column(String(71), primary_key=True)
    observer_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

class DeploymentNonce(Base):
    __tablename__ = "deployment_nonces"
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id"), primary_key=True)
    identity_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    nonce: Mapped[str] = mapped_column(String(128), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)

class DeploymentAction(Base):
    __tablename__ = "deployment_actions"
    __table_args__ = (UniqueConstraint("project_id", "idempotency_key"),)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id"), primary_key=True)
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(String(128))
    request_digest: Mapped[str] = mapped_column(String(71))
    request: Mapped[dict] = mapped_column(JSON)
    contract: Mapped[dict] = mapped_column(JSON)
    phase: Mapped[str] = mapped_column(String(32))
    admitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    cutoff: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    execution: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    observation: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    observation_received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    qa_evidence: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    qa_received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

class DeploymentDispatch(Base):
    __tablename__ = "deployment_dispatch"
    __table_args__ = (
        ForeignKeyConstraint(["project_id", "action_id"], ["deployment_actions.project_id", "deployment_actions.id"]),
        Index("ix_deployment_dispatch_pending", "project_id", "state", "lease_end"),
    )
    project_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    action_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    state: Mapped[str] = mapped_column(String(16))
    generation: Mapped[int] = mapped_column(default=0)
    worker_id: Mapped[str | None] = mapped_column(String(64))
    lease_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

class DeploymentEvent(Base):
    __tablename__ = "deployment_events"
    __table_args__ = (
        ForeignKeyConstraint(["project_id", "action_id"], ["deployment_actions.project_id", "deployment_actions.id"]),
    )
    project_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    action_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    sequence: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(32))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    data: Mapped[dict] = mapped_column(JSON)
