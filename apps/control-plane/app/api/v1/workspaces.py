"""Shared workspace boundaries. The caller supplies a selector, never authority."""

from datetime import datetime
from enum import Enum
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import verify_bearer_token
from app.db.database import get_db

SESSION = Depends(get_db)
router = APIRouter(prefix="/workspaces", tags=["workspaces"])


class Role(str, Enum):
    owner = "owner"
    admin = "admin"
    lead = "lead"
    developer = "developer"
    reviewer = "reviewer"


READ = {"projects.read"}
MANAGE = READ | {"members.manage", "projects.manage", "audit.read"}
RIGHTS = {
    Role.owner: MANAGE | {"organization.manage"},
    Role.admin: MANAGE,
    Role.lead: READ | {"policies.manage", "reviews.write"},
    Role.developer: READ | {"runs.submit"},
    Role.reviewer: READ | {"reviews.write"},
}


class Membership(BaseModel):
    org_id: UUID
    user_id: UUID
    role: Role


class Invitation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: UUID
    role: Role


class Pending(Membership):
    id: UUID
    expires_at: datetime


class NewProject(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=160)


class ProjectView(NewProject):
    id: UUID
    org_id: UUID


async def context(db, actor, org=""):
    await db.execute(
        text("""
        SELECT set_config('app.workspace_actor',:actor,true),
               set_config('app.workspace_org',:org,true),
               set_config('app.current_project_id','',true)
    """),
        {"actor": str(actor), "org": str(org)},
    )


async def actor(authorization: str | None = Header(None), db: AsyncSession = SESSION):
    if db.get_bind().dialect.name != "postgresql" or not settings.rls_enabled:
        raise HTTPException(503, "Shared workspaces require PostgreSQL and RLS")
    token, user = await verify_bearer_token(authorization, db)
    if "workflo:workspace" not in token.scopes:
        raise HTTPException(403, "Identity scope required")
    await context(db, user.id)
    return user.id


async def authorize(db, uid, org, permission):
    await db.execute(
        text("SELECT pg_advisory_xact_lock_shared(hashtextextended(:org,1))"),
        {"org": str(org)},
    )
    # With no active org the roster policy returns only the actor's memberships.
    role = await db.scalar(
        text("""
        SELECT role FROM organization_memberships
        WHERE org_id=:org AND user_id=:uid
    """),
        {"org": str(org), "uid": uid},
    )
    if not role:
        raise HTTPException(404, "Workspace unavailable")
    if permission not in RIGHTS[Role(role)]:
        raise HTTPException(403, "Permission denied")
    await context(db, uid, org)
    return role


async def audit(db, action, target):
    await db.execute(
        text("""
        INSERT INTO workspace_audit(org_id,actor,action,target)
        VALUES(wf_org(),wf_actor(),:action,:target)
    """),
        {"action": action, "target": str(target)},
    )


async def enroll_owner(db, uid, org):
    await context(db, uid, org)
    await db.execute(
        text("INSERT INTO organization_memberships VALUES(wf_org(),wf_actor(),'owner')")
    )
    await audit(db, "organization.created", org)


@router.get("", response_model=list[Membership])
async def memberships(uid: str = Depends(actor), db: AsyncSession = SESSION):
    return (
        (
            await db.execute(
                text("""
        SELECT * FROM organization_memberships WHERE user_id=wf_actor() ORDER BY org_id
    """)
            )
        )
        .mappings()
        .all()
    )


@router.get("/invitations", response_model=list[Pending])
async def pending(uid: str = Depends(actor), db: AsyncSession = SESSION):
    return (
        (
            await db.execute(
                text("""
        SELECT * FROM workspace_invitations WHERE user_id=wf_actor() AND expires_at>now()
    """)
            )
        )
        .mappings()
        .all()
    )


@router.post("/invitations/{invite_id}/accept", response_model=Membership)
async def accept(
    invite_id: UUID, uid: str = Depends(actor), db: AsyncSession = SESSION
):
    org = await db.scalar(
        text("""
        SELECT org_id FROM workspace_invitations WHERE id=:id AND user_id=wf_actor()
    """),
        {"id": invite_id},
    )
    if not org:
        raise HTTPException(404, "Invitation unavailable")
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:org,1))"),
        {"org": str(org)},
    )
    await context(db, uid, org)
    row = (
        (
            await db.execute(
                text("""
        DELETE FROM workspace_invitations WHERE id=:id AND user_id=wf_actor()
        AND org_id=wf_org() AND expires_at>clock_timestamp() RETURNING role,issuer
    """),
                {"id": invite_id},
            )
        )
        .mappings()
        .first()
    )
    if not row:
        raise HTTPException(404, "Invitation unavailable")
    issuer = await db.scalar(
        text("""
        SELECT role FROM organization_memberships WHERE org_id=wf_org() AND user_id=:issuer
    """),
        {"issuer": row["issuer"]},
    )
    if issuer not in ("owner", "admin") or (
        row["role"] == "admin" and issuer != "owner"
    ):
        raise HTTPException(404, "Invitation unavailable")
    await db.execute(
        text("""
        INSERT INTO organization_memberships VALUES(wf_org(),wf_actor(),:role)
    """),
        {"role": row["role"]},
    )
    await audit(db, "membership.accepted", invite_id)
    await db.commit()
    return Membership(org_id=org, user_id=uid, role=row["role"])


@router.get("/{org}/members", response_model=list[Membership])
async def roster(org: UUID, uid: str = Depends(actor), db: AsyncSession = SESSION):
    await authorize(db, uid, org, "members.manage")
    return (
        (
            await db.execute(
                text("""
        SELECT * FROM organization_memberships WHERE org_id=wf_org() ORDER BY user_id
    """)
            )
        )
        .mappings()
        .all()
    )


@router.post("/{org}/invitations", response_model=Pending, status_code=201)
async def invite(
    org: UUID,
    body: Invitation,
    uid: str = Depends(actor),
    db: AsyncSession = SESSION,
):
    role = await authorize(db, uid, org, "members.manage")
    if body.role == Role.owner or (body.role == Role.admin and role != "owner"):
        raise HTTPException(403, "Role unavailable")
    params = {"user": str(body.user_id), "role": body.role.value, "id": uuid4()}
    await db.execute(
        text("""
        DELETE FROM workspace_invitations WHERE org_id=wf_org() AND user_id=:user
        AND expires_at<=now()
    """),
        params,
    )
    try:
        row = (
            (
                await db.execute(
                    text("""
            INSERT INTO workspace_invitations(id,org_id,user_id,role,issuer)
            SELECT :id,wf_org(),CAST(:user AS text),:role,wf_actor()
            WHERE NOT EXISTS(SELECT 1 FROM organization_memberships WHERE org_id=wf_org() AND user_id=:user)
            ON CONFLICT DO NOTHING RETURNING *
        """),
                    params,
                )
            )
            .mappings()
            .first()
        )
    except IntegrityError:
        raise HTTPException(409, "Invitation unavailable") from None
    if not row:
        raise HTTPException(409, "Invitation unavailable")
    await audit(db, "invitation.created." + body.role.value, body.user_id)
    await db.commit()
    return row


@router.delete("/{org}/members/{member}", status_code=204)
async def remove(
    org: UUID,
    member: UUID,
    uid: str = Depends(actor),
    db: AsyncSession = SESSION,
):
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:org,1))"),
        {"org": str(org)},
    )
    role = await authorize(db, uid, org, "members.manage")
    params = {"member": str(member)}
    target = await db.scalar(
        text("""
        SELECT role FROM organization_memberships WHERE org_id=wf_org() AND user_id=:member
    """),
        params,
    )
    if target == "owner" or (target == "admin" and role != "owner"):
        raise HTTPException(403, "Role protected")
    if not target:
        raise HTTPException(404, "Member unavailable")
    await db.execute(
        text("""
        DELETE FROM workspace_invitations WHERE org_id=wf_org() AND issuer=:member
    """),
        params,
    )
    await db.execute(
        text("""
        DELETE FROM organization_memberships WHERE org_id=wf_org() AND user_id=:member
    """),
        params,
    )
    await audit(db, "membership.revoked", member)
    await db.commit()


@router.get("/{org}/projects", response_model=list[ProjectView])
async def projects(org: UUID, uid: str = Depends(actor), db: AsyncSession = SESSION):
    role = await authorize(db, uid, org, "projects.read")
    return (
        (
            await db.execute(
                text("""
        SELECT id,org_id,name FROM projects p WHERE p.org_id=wf_org()
        AND (:admin OR EXISTS(SELECT 1 FROM project_memberships m WHERE m.org_id=p.org_id
             AND m.project_id=p.id AND m.user_id=wf_actor())) ORDER BY name,id
    """),
                {"admin": role in ("owner", "admin")},
            )
        )
        .mappings()
        .all()
    )


@router.post("/{org}/projects", response_model=ProjectView, status_code=201)
async def create_project(
    org: UUID,
    body: NewProject,
    uid: str = Depends(actor),
    db: AsyncSession = SESSION,
):
    await authorize(db, uid, org, "projects.manage")
    pid = str(uuid4())
    await db.execute(
        text("""
        INSERT INTO projects(id,org_id,name,config_json) VALUES(:pid,wf_org(),:name,'{}')
    """),
        {"pid": pid, "name": body.name},
    )
    await audit(db, "project.created", pid)
    await db.commit()
    return ProjectView(id=pid, org_id=org, name=body.name)


@router.put("/{org}/projects/{project}/members/{member}", status_code=204)
async def grant(
    org: UUID,
    project: UUID,
    member: UUID,
    uid: str = Depends(actor),
    db: AsyncSession = SESSION,
):
    await authorize(db, uid, org, "projects.manage")
    result = await db.execute(
        text("""
        INSERT INTO project_memberships
        SELECT p.org_id,p.id,m.user_id FROM projects p
        JOIN organization_memberships m ON m.org_id=p.org_id
        WHERE p.org_id=wf_org() AND p.id=:pid AND m.user_id=:member
        ON CONFLICT DO NOTHING
    """),
        {"pid": str(project), "member": str(member)},
    )
    if not result.rowcount:
        raise HTTPException(409, "Grant unavailable")
    await audit(db, "project.granted", f"{project}/{member}")
    await db.commit()


@router.get("/{org}/audit")
async def activity(org: UUID, uid: str = Depends(actor), db: AsyncSession = SESSION):
    await authorize(db, uid, org, "audit.read")
    return (
        (
            await db.execute(
                text("""
        SELECT * FROM workspace_audit WHERE org_id=wf_org() ORDER BY occurred_at DESC LIMIT 100
    """)
            )
        )
        .mappings()
        .all()
    )


@router.delete("/{org}/projects/{project}/members/{member}", status_code=204)
async def ungrant(
    org: UUID,
    project: UUID,
    member: UUID,
    uid: str = Depends(actor),
    db: AsyncSession = SESSION,
):
    await authorize(db, uid, org, "projects.manage")
    result = await db.execute(
        text("""
        DELETE FROM project_memberships WHERE org_id=wf_org() AND project_id=:pid AND user_id=:member
    """),
        {"pid": str(project), "member": str(member)},
    )
    if not result.rowcount:
        raise HTTPException(404, "Grant unavailable")
    await audit(db, "project.revoked", f"{project}/{member}")
    await db.commit()


@router.delete("/{org}/invitations/{invitation}", status_code=204)
async def cancel(
    org: UUID,
    invitation: UUID,
    uid: str = Depends(actor),
    db: AsyncSession = SESSION,
):
    role = await authorize(db, uid, org, "members.manage")
    result = await db.execute(
        text("""
        DELETE FROM workspace_invitations WHERE org_id=wf_org() AND id=:id
        AND (role <> 'admin' OR :owner)
    """),
        {"id": invitation, "owner": role == "owner"},
    )
    if not result.rowcount:
        raise HTTPException(404, "Invitation unavailable")
    await audit(db, "invitation.revoked", invitation)
    await db.commit()


@router.get("/{org}/invitations", response_model=list[Pending])
async def outgoing(org: UUID, uid: str = Depends(actor), db: AsyncSession = SESSION):
    await authorize(db, uid, org, "members.manage")
    rows = await db.execute(
        text("""
        SELECT id, org_id, user_id, role, expires_at FROM workspace_invitations
        WHERE org_id=wf_org() AND expires_at>now() ORDER BY expires_at,id
    """)
    )
    return rows.mappings().all()


@router.get("/{org}/projects/{project}/members", response_model=list[Membership])
async def grants(
    org: UUID, project: UUID, uid: str = Depends(actor), db: AsyncSession = SESSION
):
    await authorize(db, uid, org, "projects.manage")
    params = {"pid": str(project)}
    if not await db.scalar(
        text("SELECT 1 FROM projects WHERE org_id=wf_org() AND id=:pid"), params
    ):
        raise HTTPException(404, "Project unavailable")
    rows = await db.execute(
        text("""
        SELECT m.org_id,m.user_id,m.role FROM project_memberships g
        JOIN organization_memberships m USING(org_id,user_id)
        WHERE g.org_id=wf_org() AND g.project_id=:pid ORDER BY m.user_id
    """),
        params,
    )
    return rows.mappings().all()
