-- 002_organization_memberships.sql
-- Production migration for explicit organization authorization.
-- Apply with the schema-owner role; do not rely on SQLAlchemy create_all.
BEGIN;

CREATE TABLE IF NOT EXISTS organization_memberships (
    id VARCHAR(36) NOT NULL PRIMARY KEY,
    organization_id VARCHAR(36) NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role VARCHAR(32) NOT NULL DEFAULT 'viewer',
    status VARCHAR(32) NOT NULL DEFAULT 'active',
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    CONSTRAINT uq_org_membership_user UNIQUE (organization_id, user_id)
);

CREATE INDEX IF NOT EXISTS ix_organization_memberships_organization_id
    ON organization_memberships (organization_id);
CREATE INDEX IF NOT EXISTS ix_organization_memberships_user_id
    ON organization_memberships (user_id);

-- No ownership backfill is performed here. The legacy schema has no
-- authoritative ownership field: users.org_id establishes association only,
-- not an owner role. Memberships must be created by an explicit, reviewed
-- provisioning path. Leaving rows unmapped is safer than granting privilege.

ALTER TABLE organization_memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE organization_memberships FORCE ROW LEVEL SECURITY;

-- PostgreSQL needs a PERMISSIVE policy before any row can be visible. The
-- permissive and restrictive predicates are intentionally identical. App
-- users may SELECT only their own membership records; no application-role
-- INSERT/UPDATE/DELETE policy is created by this migration.
DROP POLICY IF EXISTS membership_user_select ON organization_memberships;
CREATE POLICY membership_user_select ON organization_memberships
    AS PERMISSIVE
    FOR SELECT
    USING (user_id = NULLIF(current_setting('app.current_user_id', true), ''));

DROP POLICY IF EXISTS membership_user_isolation ON organization_memberships;
CREATE POLICY membership_user_isolation ON organization_memberships
    AS RESTRICTIVE
    FOR SELECT
    USING (user_id = NULLIF(current_setting('app.current_user_id', true), ''));

COMMIT;
