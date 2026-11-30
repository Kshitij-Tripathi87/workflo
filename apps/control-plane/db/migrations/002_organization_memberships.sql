-- 002_organization_memberships.sql
-- Production migration for explicit organization authorization.
-- Apply with the schema-owner role; do not rely on SQLAlchemy create_all.
BEGIN;

-- This marker is populated only for organizations created by the current
-- signup flow. Existing organizations remain NULL and are NOT promoted from
-- legacy users.org_id associations.
ALTER TABLE organizations
    ADD COLUMN IF NOT EXISTS created_by_user_id VARCHAR(36);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
          FROM pg_constraint
         WHERE conrelid = 'organizations'::regclass
           AND conname = 'fk_organizations_created_by_user_id'
    ) THEN
        ALTER TABLE organizations
            ADD CONSTRAINT fk_organizations_created_by_user_id
            FOREIGN KEY (created_by_user_id)
            REFERENCES users(id)
            ON DELETE SET NULL;
    END IF;
END
$$;

CREATE INDEX IF NOT EXISTS ix_organizations_created_by_user_id
    ON organizations (created_by_user_id);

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

-- No legacy owner backfill is performed. New organization creators can be
-- granted owner membership only when their user ID matches the explicit
-- created_by_user_id marker set by the signup transaction.
ALTER TABLE organization_memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE organization_memberships FORCE ROW LEVEL SECURITY;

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

-- The only application-role write allowed by this migration is initial
-- creator self-provisioning. It cannot add another user, select an arbitrary
-- organization, grant a non-owner role, or promote a legacy organization.
DROP POLICY IF EXISTS membership_creator_owner_insert ON organization_memberships;
CREATE POLICY membership_creator_owner_insert ON organization_memberships
    AS PERMISSIVE
    FOR INSERT
    WITH CHECK (
        user_id = NULLIF(current_setting('app.current_user_id', true), '')
        AND role = 'owner'
        AND status = 'active'
        AND EXISTS (
            SELECT 1
              FROM organizations o
             WHERE o.id = organization_id
               AND o.created_by_user_id =
                   NULLIF(current_setting('app.current_user_id', true), '')
        )
    );

COMMIT;
