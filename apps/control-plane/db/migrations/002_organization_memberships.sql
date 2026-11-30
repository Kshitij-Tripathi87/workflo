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
DECLARE
    constraint_is_deferred BOOLEAN;
BEGIN
    SELECT condeferrable AND condeferred
      INTO constraint_is_deferred
      FROM pg_constraint
     WHERE conrelid = 'organizations'::regclass
       AND conname = 'fk_organizations_created_by_user_id';

    IF constraint_is_deferred IS DISTINCT FROM TRUE THEN
        ALTER TABLE organizations
            DROP CONSTRAINT IF EXISTS fk_organizations_created_by_user_id;
        ALTER TABLE organizations
            ADD CONSTRAINT fk_organizations_created_by_user_id
            FOREIGN KEY (created_by_user_id)
            REFERENCES users(id)
            DEFERRABLE INITIALLY DEFERRED;
    END IF;
END
$$;

CREATE INDEX IF NOT EXISTS ix_organizations_created_by_user_id
    ON organizations (created_by_user_id);

-- The creator marker is immutable after INSERT. This is important because
-- the runtime role has broad table privileges under the deployment runbook;
-- without this trigger it could UPDATE a legacy NULL marker to its own user
-- ID and then satisfy membership_creator_owner_insert.
CREATE OR REPLACE FUNCTION enforce_organization_creator_immutable()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.created_by_user_id IS DISTINCT FROM OLD.created_by_user_id THEN
        RAISE EXCEPTION 'organizations.created_by_user_id is immutable after creation'
            USING ERRCODE = '42501';
    END IF;
    RETURN NEW;
END
$$;

DROP TRIGGER IF EXISTS organizations_creator_immutable ON organizations;
CREATE TRIGGER organizations_creator_immutable
    BEFORE UPDATE OF created_by_user_id ON organizations
    FOR EACH ROW
    EXECUTE FUNCTION enforce_organization_creator_immutable();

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
