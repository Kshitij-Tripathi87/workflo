"""Common indexed token lifecycle for both OAuth prefixes."""

import hmac
import re
from uuid import uuid4

from sqlalchemy import select, text, update

from app.core import envelope
from app.core.config import settings
from app.core.crypto import hash_token, utc_now, verify_access_token, verify_token
from app.db.models import OAuthToken as Pair


def keys(cfg=settings):
    result = {}
    for entry in cfg.token_lookup_keys.split(","):
        if not re.fullmatch(r"[1-9][0-9]{0,8}:[0-9a-fA-F]{64}", entry):
            raise ValueError("Invalid lookup key configuration")
        version, value = entry.split(":")
        key = bytes.fromhex(value)
        if (
            int(version) in result
            or key in result.values()
            or len(result) >= 3
            or value.lower() in (cfg.master_kek_hex.lower(), cfg.jwt_secret.lower())
            or key == cfg.jwt_secret.encode()
            or not any(key)
        ):
            raise ValueError("Invalid lookup key configuration")
        result[int(version)] = key
    return result


def digest(key, kind, raw):
    return hmac.digest(key, (kind + ":" + raw).encode(), "sha256").hex()


async def credentials(db, org, access, refresh, family=None):
    if not org or not envelope.is_enabled():
        raise RuntimeError("Organization and credential encryption required")
    version, key = next(iter(keys().items()))
    return {
        "token_format_version": 1,
        "lookup_version": version,
        "family_id": family or str(uuid4()),
        "access_digest": digest(key, "access", access),
        "refresh_digest": digest(key, "refresh", refresh),
        "access_token_hash": await envelope.protect(db, org, hash_token(access)),
        "refresh_token_hash": await envelope.protect(db, org, hash_token(refresh)),
    }


async def lookup(db, kind, raw, client=None, subject=None):
    if not raw or len(raw) > 8192:
        return None
    candidates = {digest(key, kind, raw): version for version, key in keys().items()}
    column = getattr(Pair, kind + "_digest")
    query = select(Pair).where(
        column.in_(candidates.keys()), Pair.token_format_version == 1
    )
    if client:
        query = query.where(Pair.client_id == client)
    row = (await db.execute(query)).scalar_one_or_none()
    if row:
        if row.lookup_version != candidates[getattr(row, kind + "_digest")]:
            return None
        stored = getattr(row, kind + "_token_hash")
        if not envelope.is_encrypted(stored) or not row.organization_id:
            return None
        if verify_token(raw, await envelope.reveal(db, row.organization_id, stored)):
            return row
    elif kind == "access" and subject:
        legacy = select(Pair).where(
            Pair.token_format_version == 0,
            Pair.user_id == subject,
            Pair.revoked_at.is_(None),
            Pair.access_token_expires_at > utc_now(),
        )
        for old in (await db.scalars(legacy)).all():
            if client and old.client_id != client:
                continue
            if verify_token(
                raw,
                await envelope.reveal(db, old.organization_id, old.access_token_hash),
            ):
                return old
    return None


async def lock_family(db, row):
    if row.family_id and db.get_bind().dialect.name == "postgresql":
        await db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:family, 0))"),
            {"family": row.family_id},
        )
    await db.refresh(row, with_for_update=True)


async def invalidate(db, row):
    now = utc_now()
    where = Pair.family_id == row.family_id if row.family_id else Pair.id == row.id
    await db.execute(
        update(Pair)
        .where(where, Pair.revoked_at.is_(None))
        .values(revoked_at=now, refresh_revoked_at=now)
    )
    await db.commit()


async def rotate(db, raw, client):
    if not client:
        return None
    row = await lookup(db, "refresh", raw, client)
    if row is None:
        return None
    await lock_family(db, row)
    if row.refresh_consumed_at or row.revoked_at or row.refresh_revoked_at:
        await invalidate(db, row)
        return None
    if row.refresh_token_expires_at <= utc_now():
        return None
    row.refresh_consumed_at = utc_now()
    return row


async def revoke(db, raw, client, hint):
    if not client:
        return False
    row = await lookup(db, "refresh", raw, client)
    if row is None:
        claims = verify_access_token(raw) or {}
        row = await lookup(db, "access", raw, client, claims.get("sub"))
    if row is None:
        return False
    await lock_family(db, row)
    await invalidate(db, row)
    return True


async def identity_context(db, uid="", email=""):
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(
            text("""
            SELECT set_config('app.workspace_actor',:uid,true),
                   set_config('app.login_email',:email,true)
        """),
            {"uid": uid, "email": email},
        )


async def verify_key_overlap(db):
    """Retain lookup keys for replay detection even on consumed credentials."""
    active = set(keys())
    referenced = set(
        await db.scalars(
            text("""
        SELECT DISTINCT lookup_version FROM oauth_tokens
        WHERE token_format_version=1 AND greatest(access_token_expires_at,
            refresh_token_expires_at) >= (now() AT TIME ZONE 'UTC') - interval '5 minutes'
    """)
        )
    )
    if referenced - active:
        raise RuntimeError("Missing lookup key version for unexpired token history")
