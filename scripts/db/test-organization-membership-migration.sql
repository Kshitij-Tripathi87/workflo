\set ON_ERROR_STOP on

-- Disposable PostgreSQL acceptance test for migration 002.
-- Run only against a throwaway database; this script creates and drops roles
-- and the phase1_membership_test schema.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'workflo_phase1_migrator') THEN
        EXECUTE 'CREATE ROLE workflo_phase1_migrator NOLOGIN NOSUPERUSER NOBYPASSRLS';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'workflo_runtime') THEN
        EXECUTE 'CREATE ROLE workflo_runtime NOLOGIN NOSUPERUSER NOBYPASSRLS';
    END IF;
END
$$;

DROP SCHEMA IF EXISTS phase1_membership_test CASCADE;
CREATE SCHEMA phase1_membership_test AUTHORIZATION workflo_phase1_migrator;
GRANT USAGE ON SCHEMA phase1_membership_test TO workflo_runtime;
-- Mirror the production deployment runbook: future tables created by the
-- schema owner inherit runtime table privileges. RLS policies, not the lack
-- of SQL privileges, constrain rows and allowed commands.
ALTER DEFAULT PRIVILEGES FOR ROLE workflo_phase1_migrator
    IN SCHEMA phase1_membership_test
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO workflo_runtime;
SET search_path TO phase1_membership_test, public;

-- Representative pre-migration schema and data. These legacy associations
-- exist BEFORE migration 002 is applied and must not be promoted.
SET ROLE workflo_phase1_migrator;
CREATE TABLE organizations (
    id VARCHAR(36) PRIMARY KEY,
    name VARCHAR(255) NOT NULL
);
CREATE TABLE users (
    id VARCHAR(36) PRIMARY KEY,
    org_id VARCHAR(36),
    project_id VARCHAR(36)
);
CREATE TABLE projects (
    id VARCHAR(36) PRIMARY KEY,
    org_id VARCHAR(36)
);
INSERT INTO organizations(id, name) VALUES ('org-legacy', 'Legacy Org');
INSERT INTO projects(id, org_id) VALUES ('project-legacy', 'org-legacy');
INSERT INTO users(id, org_id, project_id)
VALUES ('user-legacy', 'org-legacy', 'project-legacy');
RESET ROLE;

-- Upgrade the real pre-migration schema and prove the DDL is repeatable.
SET ROLE workflo_phase1_migrator;
\ir ../../apps/control-plane/db/migrations/002_organization_memberships.sql
\ir ../../apps/control-plane/db/migrations/002_organization_memberships.sql
RESET ROLE;

DO $$
DECLARE
    rls_enabled BOOLEAN;
    rls_forced BOOLEAN;
    membership_policy_count BIGINT;
    membership_count BIGINT;
    creator_id TEXT;
BEGIN
    SELECT relrowsecurity, relforcerowsecurity
      INTO rls_enabled, rls_forced
      FROM pg_class
     WHERE oid = 'organization_memberships'::regclass;
    IF NOT rls_enabled OR NOT rls_forced THEN
        RAISE EXCEPTION 'organization_memberships must have ENABLE and FORCE ROW LEVEL SECURITY';
    END IF;

    SELECT COUNT(*) INTO membership_policy_count
      FROM pg_policies
     WHERE schemaname = current_schema()
       AND tablename = 'organization_memberships'
       AND policyname IN (
           'membership_user_select',
           'membership_user_isolation',
           'membership_creator_owner_insert'
       );
    IF membership_policy_count <> 3 THEN
        RAISE EXCEPTION 'expected two membership SELECT policies and one creator INSERT policy, found %', membership_policy_count;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = 'organization_memberships'::regclass
           AND conname = 'uq_org_membership_user'
           AND contype = 'u'
    ) THEN
        RAISE EXCEPTION 'missing organization/user uniqueness constraint';
    END IF;

    IF (SELECT COUNT(*) FROM pg_constraint
         WHERE conrelid = 'organization_memberships'::regclass
           AND contype = 'f') <> 2 THEN
        RAISE EXCEPTION 'expected organization and user foreign keys';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = 'organizations'::regclass
           AND conname = 'fk_organizations_created_by_user_id'
           AND contype = 'f'
           AND condeferrable
           AND condeferred
    ) THEN
        RAISE EXCEPTION 'organization creator FK must be DEFERRABLE INITIALLY DEFERRED';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_trigger t
        JOIN pg_class c ON c.oid = t.tgrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = current_schema()
          AND c.relname = 'organizations'
          AND t.tgname = 'organizations_creator_immutable'
          AND NOT t.tgisinternal
    ) THEN
        RAISE EXCEPTION 'missing immutable organization creator trigger';
    END IF;

    SELECT created_by_user_id INTO creator_id
      FROM organizations WHERE id = 'org-legacy';
    IF creator_id IS NOT NULL THEN
        RAISE EXCEPTION 'legacy organization unexpectedly received creator %', creator_id;
    END IF;

    SELECT COUNT(*) INTO membership_count FROM organization_memberships;
    IF membership_count <> 0 THEN
        RAISE EXCEPTION 'migration unexpectedly backfilled % legacy memberships', membership_count;
    END IF;
END
$$;

-- A new organization is inserted with its creator marker already set.
-- The deferred FK permits insertion of its user row later in this transaction.
BEGIN;
INSERT INTO organizations(id, name, created_by_user_id)
VALUES ('org-new', 'New Org', 'user-new');
INSERT INTO projects(id, org_id)
VALUES ('project-new', 'org-new');
INSERT INTO users(id, org_id, project_id)
VALUES ('user-new', 'org-new', 'project-new');
COMMIT;

-- Explicit FK and uniqueness behavior, exercised against the migrated schema.
DO $$
BEGIN
    BEGIN
        INSERT INTO organization_memberships
            (id, organization_id, user_id, role, status, created_at)
        VALUES
            ('membership-invalid-org', 'missing-org', 'user-new', 'owner', 'active', CURRENT_TIMESTAMP);
        RAISE EXCEPTION 'invalid organization foreign key unexpectedly succeeded';
    EXCEPTION WHEN foreign_key_violation THEN
        NULL;
    END;
END
$$;

-- No manual post-migration GRANT is used here. The table privileges must
-- be inherited from the schema-owner default privileges above, exactly as in
-- the production deployment runbook.

-- A non-owner, non-superuser, non-BYPASSRLS application role can create an
-- owner membership only for itself and only for a newly-created org whose
-- creator marker names that same user.
BEGIN;
SET LOCAL ROLE workflo_runtime;
SELECT set_config('app.current_user_id', 'user-new', true);
INSERT INTO organization_memberships
    (id, organization_id, user_id, role, status, created_at)
VALUES
    ('membership-new', 'org-new', 'user-new', 'owner', 'active', CURRENT_TIMESTAMP);

DO $$
BEGIN
    BEGIN
        INSERT INTO organization_memberships
            (id, organization_id, user_id, role, status, created_at)
        VALUES
            ('membership-other-user-forbidden', 'org-new', 'user-legacy', 'owner', 'active', CURRENT_TIMESTAMP);
        RAISE EXCEPTION 'creator unexpectedly inserted a membership for another user';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;

    PERFORM set_config('app.current_user_id', 'user-legacy', true);
    BEGIN
        UPDATE organizations
           SET created_by_user_id = 'user-legacy'
         WHERE id = 'org-legacy';
        RAISE EXCEPTION 'runtime role unexpectedly mutated a legacy creator marker';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;

    BEGIN
        INSERT INTO organization_memberships
            (id, organization_id, user_id, role, status, created_at)
        VALUES
            ('membership-legacy-forbidden', 'org-legacy', 'user-legacy', 'owner', 'active', CURRENT_TIMESTAMP);
        RAISE EXCEPTION 'legacy user unexpectedly self-promoted to owner';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;

    PERFORM set_config('app.current_user_id', 'user-new', true);
    BEGIN
        INSERT INTO organization_memberships
            (id, organization_id, user_id, role, status, created_at)
        VALUES
            ('membership-non-owner-forbidden', 'org-new', 'user-new', 'viewer', 'active', CURRENT_TIMESTAMP);
        RAISE EXCEPTION 'creator unexpectedly inserted a non-owner role';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;

    BEGIN
        INSERT INTO organization_memberships
            (id, organization_id, user_id, role, status, created_at)
        VALUES
            ('membership-duplicate', 'org-new', 'user-new', 'owner', 'active', CURRENT_TIMESTAMP);
        RAISE EXCEPTION 'duplicate organization/user membership unexpectedly succeeded';
    EXCEPTION WHEN unique_violation THEN
        NULL;
    END;
END
$$;

DO $$
DECLARE visible_count BIGINT; affected BIGINT;
BEGIN
    SELECT COUNT(*) INTO visible_count FROM organization_memberships;
    IF visible_count <> 1 THEN
        RAISE EXCEPTION 'new creator should see exactly one membership, saw %', visible_count;
    END IF;
    IF NOT has_table_privilege(current_user, 'organization_memberships', 'SELECT')
       OR NOT has_table_privilege(current_user, 'organization_memberships', 'INSERT') THEN
        RAISE EXCEPTION 'runtime role did not inherit SELECT/INSERT table privileges';
    END IF;

    -- The runbook grants table-level DML to the runtime role, but FORCE RLS
    -- and the absence of UPDATE/DELETE policies must still deny row changes.
    UPDATE organization_memberships SET role = 'admin'
     WHERE organization_id = 'org-new' AND user_id = 'user-new';
    GET DIAGNOSTICS affected = ROW_COUNT;
    IF affected <> 0 THEN
        RAISE EXCEPTION 'RLS unexpectedly permitted membership UPDATE';
    END IF;

    DELETE FROM organization_memberships
     WHERE organization_id = 'org-new' AND user_id = 'user-new';
    GET DIAGNOSTICS affected = ROW_COUNT;
    IF affected <> 0 THEN
        RAISE EXCEPTION 'RLS unexpectedly permitted membership DELETE';
    END IF;
END
$$;
ROLLBACK;

-- No identity context reveals no membership rows, including the legacy user.
BEGIN;
SET LOCAL ROLE workflo_runtime;
DO $$
DECLARE visible_count BIGINT;
BEGIN
    SELECT COUNT(*) INTO visible_count FROM organization_memberships;
    IF visible_count <> 0 THEN
        RAISE EXCEPTION 'missing user context exposed % memberships', visible_count;
    END IF;
END
$$;
ROLLBACK;

-- Verify the application role cannot bypass RLS.
DO $$
DECLARE is_super BOOLEAN; can_bypass BOOLEAN;
BEGIN
    SELECT rolsuper, rolbypassrls INTO is_super, can_bypass
      FROM pg_roles WHERE rolname = 'workflo_runtime';
    IF is_super OR can_bypass THEN
        RAISE EXCEPTION 'test API role must not be superuser or BYPASSRLS';
    END IF;
END
$$;

DROP SCHEMA phase1_membership_test CASCADE;
DROP ROLE workflo_runtime;
DROP ROLE workflo_phase1_migrator;

\echo 'PASS: migration 002 upgrades/reruns on a populated legacy schema, leaves legacy owners unmapped, and enforces creator-only owner provisioning under PostgreSQL RLS.'
