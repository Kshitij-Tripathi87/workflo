"""Shadow scheduler. Run inside the trusted service with a private PostgreSQL connection."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from workflo_worker_host.shadow_admission import Admission, Grant

DDL = """
CREATE SCHEMA IF NOT EXISTS wf_shadow;
REVOKE ALL ON SCHEMA wf_shadow FROM PUBLIC;
CREATE TABLE IF NOT EXISTS wf_shadow.keys(
  tenant text NOT NULL, kid text NOT NULL, pub bytea NOT NULL UNIQUE,
  revoked_at timestamptz, PRIMARY KEY(tenant,kid));
CREATE TABLE IF NOT EXISTS wf_shadow.jobs(
  tenant text NOT NULL,kid text NOT NULL,mission text NOT NULL,
  fingerprint text PRIMARY KEY, attempt text NOT NULL UNIQUE,
  sandbox text NOT NULL UNIQUE, assignment text NOT NULL UNIQUE,
  issued bigint NOT NULL,expires bigint NOT NULL,host text NOT NULL,
  claimed_at timestamptz, cancelled_at timestamptz,
  FOREIGN KEY(tenant,kid) REFERENCES wf_shadow.keys(tenant,kid));
"""


@dataclass(frozen=True)
class OnlineGrant(Grant):
    def message(self):
        return b"workflo.online.v1\x00" + super().message()


async def enroll(db, tenant, kid, public):
    if len(public) != 32 or not tenant.strip() or not kid.strip():
        raise ValueError("invalid key")
    await db.execute(
        "INSERT INTO wf_shadow.keys(tenant,kid,pub) VALUES($1,$2,$3)",
        tenant,
        kid,
        public,
    )


async def revoke(db, tenant, kid):
    return await db.execute(
        "UPDATE wf_shadow.keys SET revoked_at=clock_timestamp() WHERE tenant=$1 AND kid=$2 AND revoked_at IS NULL",
        tenant,
        kid,
    )


async def lock_key(db, tenant, kid, public):
    key = await db.fetchval(
        "SELECT pub FROM wf_shadow.keys WHERE tenant=$1 AND kid=$2 AND revoked_at IS NULL FOR UPDATE",
        tenant,
        kid,
    )
    if key is None or key != public:
        raise PermissionError("key absent or revoked")


async def issue(
    db,
    job,
    *,
    tenant,
    mission,
    host,
    kid,
    key: Ed25519PrivateKey,
    uid,
    gid,
    lifetime=120,
):
    """Caller supplies authorized scope from scheduler state. Never expose as a public endpoint."""
    if (
        job.signature is not None
        or not 1 <= lifetime <= 300
        or job.issued_by != "shadow-scheduler"
    ):
        raise ValueError("unexpected scheduler input")
    public = key.public_key().public_bytes_raw()
    async with db.transaction():
        await lock_key(db, tenant, kid, public)
        now = await db.fetchval("SELECT clock_timestamp()")
        age = (now - datetime.fromisoformat(job.issued_at)).total_seconds()
        if not 0 <= age <= 30:
            raise ValueError("stale job")
        g = OnlineGrant(
            tenant,
            mission,
            host,
            kid,
            job.issued_by,
            job.digest(),
            int(datetime.fromisoformat(job.issued_at).timestamp()),
            int(now.timestamp()) + lifetime,
            uid,
            gid,
        )
        if g.expires - g.issued > 300:
            raise ValueError("grant window exceeds 300 seconds")
        signed = job.model_copy(update={"signature": key.sign(g.message()).hex()})
        from pathlib import Path

        Admission(g, public, Path(".")).validate(signed, uid, gid)
        await db.execute(
            """INSERT INTO wf_shadow.jobs(tenant,kid,mission,fingerprint,attempt,sandbox,assignment,issued,expires,host)
         VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)""",
            tenant,
            kid,
            mission,
            g.assignment_digest,
            job.attempt_id,
            job.sandbox_id,
            job.assignment_id,
            g.issued,
            g.expires,
            host,
        )
    return g, signed


async def reconcile(db, tenant, mission, fingerprint):
    """Lost acknowledgement is observable, never permission to execute again."""
    return await db.fetchval(
        """SELECT CASE WHEN claimed_at IS NOT NULL THEN 'spent'
      WHEN cancelled_at IS NOT NULL OR revoked_at IS NOT NULL THEN 'revoked'
      WHEN clock_timestamp()>=to_timestamp(expires) THEN 'expired' ELSE 'pending' END
      FROM wf_shadow.jobs JOIN wf_shadow.keys USING(tenant,kid)
      WHERE tenant=$1 AND mission=$2 AND fingerprint=$3""",
        tenant,
        mission,
        fingerprint,
    )


async def claim(db, auth, job, uid, gid):
    g = auth.grant
    if type(g) is not OnlineGrant:
        raise PermissionError("online credential required")
    auth.validate(job, uid, gid)
    async with db.transaction():
        await lock_key(db, g.tenant, g.key_id, auth.public_key)
        consumed = await db.fetchval(
            """UPDATE wf_shadow.jobs SET claimed_at=clock_timestamp()
          WHERE tenant=$1 AND kid=$2 AND mission=$3 AND fingerprint=$4 AND host=$5
          AND issued=$6 AND expires=$7 AND claimed_at IS NULL AND cancelled_at IS NULL
          AND clock_timestamp()>=to_timestamp(issued) AND clock_timestamp()<to_timestamp(expires)
          RETURNING claimed_at""",
            g.tenant,
            g.key_id,
            g.mission,
            g.assignment_digest,
            g.host,
            g.issued,
            g.expires,
        )
        if not consumed:
            raise PermissionError("missing, expired, cancelled or spent")


@dataclass(frozen=True)
class OnlineAdmission(Admission):
    """Synchronous VMM manager entry point. Connection belongs to the trusted launcher."""

    dsn: str = field(repr=False)
    host: str

    def consume(self, job, uid, gid):
        if self.host != self.grant.host:
            raise PermissionError("wrong host")

        async def spend():
            import asyncpg

            db = await asyncpg.connect(self.dsn, timeout=4, command_timeout=5)
            try:
                await claim(db, self, job, uid, gid)
            finally:
                await db.close()

        asyncio.run(spend())
        self.reserve(job)
