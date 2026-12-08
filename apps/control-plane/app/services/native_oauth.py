"""Native device-grant lineage and personal-project binding."""

from hashlib import sha256

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import utc_now, verify_access_token, verify_token
from app.db.database import set_tenant_context
from app.db.models import NativeOAuthGrant, OAuthToken, Project, User


NATIVE_CLIENT = "workflo_cli"
NATIVE_AUDIENCE = "workflo-v2"
OPERATOR_SCOPE = "workflo:runners:manage"
DEPLOYMENT_OPERATOR_SCOPE = "workflo:deployments:manage"
OPERATOR_SCOPES = frozenset({OPERATOR_SCOPE, DEPLOYMENT_OPERATOR_SCOPE})


def refresh_digest(raw_token: str) -> str:
    # Refresh credentials are generated with 256 bits of random entropy.
    return sha256(raw_token.encode()).hexdigest()


async def personal_project(db: AsyncSession, user: User) -> Project | None:
    if not user.project_id or user.project_id == "default" or not user.org_id:
        return None
    await set_tenant_context(db, user.project_id)
    return await db.scalar(select(Project).where(
        Project.id == user.project_id, Project.org_id == user.org_id,
    ))


async def is_personal_owner(db: AsyncSession, user: User, project: Project) -> bool:
    """A second user bound to the project falls outside the M1 personal model."""
    other_owner = await db.scalar(select(User.id).where(
        User.project_id == project.id, User.id != user.id,
    ).limit(1))
    return user.project_id == project.id and other_owner is None


async def find_native_refresh(db: AsyncSession, raw_token: str, client_id: str) -> OAuthToken | None:
    return await db.scalar(select(OAuthToken).join(NativeOAuthGrant).where(
        NativeOAuthGrant.refresh_digest == refresh_digest(raw_token),
        OAuthToken.client_id == client_id,
    ))


async def find_native_access(db: AsyncSession, raw_token: str, client_id: str) -> OAuthToken | None:
    claims = verify_access_token(raw_token, allow_expired=True)
    if not claims or claims.get("aud") != NATIVE_AUDIENCE or not isinstance(claims.get("jti"), str):
        return None
    token = await db.scalar(select(OAuthToken).join(NativeOAuthGrant).where(
        OAuthToken.id == claims["jti"], OAuthToken.client_id == client_id,
    ))
    return token if token and verify_token(raw_token, token.access_token_hash) else None


async def lock_native_family(db: AsyncSession, token: OAuthToken) -> NativeOAuthGrant | None:
    grant = await db.get(NativeOAuthGrant, token.id)
    if grant is not None:
        # Always lock the original grant. Locking different descendants would
        # let an old-token replay race a simultaneous rotation of the active one.
        await db.get(NativeOAuthGrant, grant.family_id, with_for_update=True)
        await db.refresh(token)
    return grant


async def revoke_token_family(db: AsyncSession, grant: NativeOAuthGrant) -> None:
    await db.execute(update(OAuthToken).where(
        OAuthToken.id.in_(select(NativeOAuthGrant.id).where(
            NativeOAuthGrant.family_id == grant.family_id,
        )),
        OAuthToken.revoked_at.is_(None),
    ).values(revoked_at=utc_now()))


async def revoke_native_token(db: AsyncSession, token: OAuthToken) -> None:
    grant = await lock_native_family(db, token)
    if grant is None:
        raise RuntimeError("native grant missing for OAuth token")
    await revoke_token_family(db, grant)
