"""Centralized authorization for user-authenticated pilot APIs."""

from dataclasses import dataclass

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import OrganizationMembership, Project, User


ROLE_PERMISSIONS = {
    "owner": frozenset({"org:read", "project:read", "run:create", "run:read", "run:cancel", "policy:write", "membership:write"}),
    "admin": frozenset({"org:read", "project:read", "run:create", "run:read", "run:cancel", "policy:write", "membership:write"}),
    "developer": frozenset({"org:read", "project:read", "run:create", "run:read", "run:cancel:self"}),
    "viewer": frozenset({"org:read", "project:read", "run:read"}),
}


@dataclass(frozen=True)
class AuthorizedContext:
    user: User
    membership: OrganizationMembership
    project: Project


async def authorize_project(
    db: AsyncSession,
    user: User,
    organization_id: str,
    project_id: str,
    permission: str,
) -> AuthorizedContext:
    """Resolve membership and project access without trusting client IDs."""
    membership = (
        await db.execute(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.user_id == user.id,
                OrganizationMembership.status == "active",
            )
        )
    ).scalar_one_or_none()
    if membership is None:
        # Do not disclose whether the organization exists to non-members.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    if permission not in ROLE_PERMISSIONS.get(membership.role, frozenset()):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient organization permission")

    # The membership check establishes the organization boundary. Bind the
    # caller-selected project ID before the RLS-protected project lookup, then
    # verify that the row belongs to the already-authorized organization.
    # An ID in this GUC is not sufficient to grant access on its own: the
    # organization predicate below remains mandatory.
    from app.db.database import set_tenant_context
    await set_tenant_context(db, project_id)

    project = (
        await db.execute(
            select(Project).where(Project.id == project_id, Project.org_id == organization_id)
        )
    ).scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    return AuthorizedContext(user=user, membership=membership, project=project)
