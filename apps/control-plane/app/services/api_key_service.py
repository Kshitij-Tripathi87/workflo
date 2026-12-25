"""Service-layer logic for API key management."""

import secrets
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ApiKey, Project, Organization
from app.core import envelope
from app.core.crypto import hash_api_key, utc_now, verify_api_key


class ApiKeyService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_key(self, project_id: str, label: str = "", scopes: list[str] | None = None) -> tuple[str, ApiKey]:
        """Create a new API key. Returns (raw_key, api_key_record)."""
        from app.db.database import set_tenant_context

        # Under production FORCE RLS, the project must be bound before looking
        # it up or inserting it. For a new project the known target ID is the
        # tenant context; for an existing project this scopes the query.
        await set_tenant_context(self.db, project_id)
        # Ensure the project exists FIRST so the key's hash can be sealed
        # under the owning org's DEK (project → org resolution).
        project = await self.db.get(Project, project_id)
        if not project:
            org = Organization(name="Default Org")
            self.db.add(org)
            await self.db.flush()
            project = Project(id=project_id, org_id=org.id, name="Default Project")
            self.db.add(project)
            await self.db.flush()

        raw_key = f"wf_live_{secrets.token_urlsafe(32)}"
        key_hash = await envelope.protect_for_project(
            self.db, project_id, hash_api_key(raw_key)
        )

        record = ApiKey(
            project_id=project_id,
            key_hash=key_hash,
            label=label,
            scopes=scopes or ["run_tests", "read_reports"],
        )
        self.db.add(record)
        await self.db.flush()
        await self.db.refresh(record)
        await self.db.commit()

        return raw_key, record

    async def validate_key(self, raw_key: str, *, project_id: str | None = None) -> ApiKey | None:
        """Validate a raw API key and return the record if valid.

        The stored hash may be envelope-encrypted (wfenc1:…): reveal it
        under the owning org's DEK before the PBKDF2 check. Legacy
        plaintext hashes verify unchanged.
        """
        from app.db.database import set_api_key_lookup_mode, set_tenant_context

        stmt = select(ApiKey)
        if project_id is not None:
            # A verified runner proof already established the tenant.
            stmt = stmt.where(ApiKey.project_id == project_id)
        result = await self.db.execute(stmt)
        # Materialize rows while the dedicated lookup policy is enabled, then
        # disable it before processing candidates. The remaining table/DEK
        # access and the last_used update are constrained to one project at a
        # time using the normal transaction-local tenant context.
        records = list(result.scalars())
        await set_api_key_lookup_mode(self.db, enabled=False)
        for record in records:
            await set_tenant_context(self.db, record.project_id)
            stored_hash = await envelope.reveal_for_project(
                self.db, record.project_id, record.key_hash
            )
            if verify_api_key(raw_key, stored_hash):
                # Check expiration (naive UTC == naive UTC; see crypto.utc_now)
                if record.expires_at and record.expires_at < utc_now():
                    return None
                # Update last_used
                record.last_used = utc_now()
                await self.db.commit()
                return record
        return None

    async def get_key(self, key_id: str) -> ApiKey | None:
        return await self.db.get(ApiKey, key_id)

    async def list_keys(self, project_id: str) -> list[ApiKey]:
        stmt = select(ApiKey).where(ApiKey.project_id == project_id)
        result = await self.db.execute(stmt)
        return list(result.scalars())

    async def revoke_key(self, key_id: str) -> bool:
        record = await self.db.get(ApiKey, key_id)
        if record:
            await self.db.delete(record)
            await self.db.commit()
            return True
        return False
