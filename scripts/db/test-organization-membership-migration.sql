\set ON_ERROR_STOP on

-- Disposable PostgreSQL acceptance test for migration 002.
-- Run only against a throwaway database; this script creates and drops roles
-- and the phase1_membership_test schema.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'workflo_phase1_migrator') THEN
        EXECUTE 'CREATE ROLE workflo_phase1_migrator NOLOGIN NOSUPERUSER NOBYPASSRLS';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'workflo_phase1_api') THEN
        EXECUTE 'CREATE ROLE workflo_phase1_api NOLOGIN NOSUPERUSER NOBYPASSRLS';
    END IF;
END
$$;

DROP SCHEMA IF EXISTS phase1_membership_test CASCADE;
CREATE SCHEMA phase1_membership_test AUTHORIZATION workflo_phase1_migrator;
SET search_path TO phase1_membership_test, public;

-- Immediately pre-migration schema, intentionally without the creator marker
-- or membership table.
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
RESET ROLE;

-- The migration must upgrade this schema and be safe to run again.
SET ROLE workflo_phase1_migrator;
\ir ../../apps/control-plane/db/migrations/002_organization_memberships.sql
\ir ../../apps/control-plane/db/migrations/002_organization_memberships.sql
RESET ROLE;

DO $$
DECLARE
    rls_enabled BOOLEAN;
    rls_forced BOOLEAN;
    membership_policy_count BIGINT;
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
    ) THEN
        RAISE EXCEPTION 'missing organization creator foreign key';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
         WHERE table_schema = current_schema()
           AND table_name = 'organizations'
           AND column_name = 'created_by_user_id'
    ) THEN
        RAISE EXCEPTION 'migration did not add organizations.created_by_user_id';
    END IF;
END
$$;

-- Seed both a new organization (creator marked) and a legacy organization
-- (creator NULL). Migration itself must not create any membership.
INSERT INTO organizations(id, name, created_by_user_id)
VALUES ('org-new', 'New Org', NULL), ('org-legacy', 'Legacy Org', NULL);
INSERT INTO projects(id, org_id)
VALUES ('project-new', 'org-new'), ('project-legacy', 'org-legacy');
INSERT INTO users(id, org_id, project_id)
VALUES
    ('user-a', 'org-new', 'project-new'),
    ('user-b', 'org-legacy', 'project-legacy');
UPDATE organizations SET created_by_user_id = 'user-a' WHERE id = 'org-new';

DO $$
DECLARE membership_count BIGINT;
BEGIN
    SELECT COUNT(*) INTO membership_count FROM organization_memberships;
    IF membership_count <> 0 THEN
        RAISE EXCEPTION 'migration unexpectedly backfilled % memberships', membership_count;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA phase1_membership_test TO workflo_phase1_api;
GRANT SELECT ON organizations TO workflo_phase1_api;
GRANT SELECT, INSERT ON organization_memberships TO workflo_phase1_api;

-- A non-owner, non-superuser, non-BYPASSRLS application role can create an
-- owner membership only for itself and only for an organization whose
-- created_by_user_id marker names that same user.
BEGIN;
SET LOCAL ROLE workflo_phase1_api;
SELECT set_config('app.current_user_id', 'user-a', true);
INSERT INTO organization_memberships
    (id, organization_id, user_id, role, status, created_at)
VALUES
    ('membership-a', 'org-new', 'user-a', 'owner', 'active', CURRENT_TIMESTAMP);

DO $$
BEGIN
    BEGIN
        INSERT INTO organization_memberships
            (id, organization_id, user_id, role, status, created_at)
        VALUES
            ('membership-b-forbidden', 'org-new', 'user-b', 'owner', 'active', CURRENT_TIMESTAMP);
        RAISE EXCEPTION 'creator unexpectedly inserted a membership for another user';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;

    BEGIN
        INSERT INTO organization_memberships
            (id, organization_id, user_id, role, status, created_at)
        VALUES
            ('membership-a-legacy-forbidden', 'org-legacy', 'user-a', 'owner', 'active', CURRENT_TIMESTAMP);
        RAISE EXCEPTION 'creator unexpectedly inserted owner membership into a legacy organization';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;

    BEGIN
        INSERT INTO organization_memberships
            (id, organization_id, user_id, role, status, created_at)
        VALUES
            ('membership-a-viewer-forbidden', 'org-new', 'user-a', 'viewer', 'active', CURRENT_TIMESTAMP);
        RAISE EXCEPTION 'creator unexpectedly inserted a non-owner role';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;
END
$$;

DO $$
DECLARE visible_count BIGINT;
BEGIN
    SELECT COUNT(*) INTO visible_count FROM organization_memberships;
    IF visible_count <> 1 THEN
        RAISE EXCEPTION 'user-a should see exactly one membership, saw %', visible_count;
    END IF;
    IF has_table_privilege(current_user, 'organization_memberships', 'UPDATE')
       OR has_table_privilege(current_user, 'organization_memberships', 'DELETE') THEN
        RAISE EXCEPTION 'API role unexpectedly has membership UPDATE/DELETE privileges';
    END IF;
END
$$;
ROLLBACK;

-- No identity context reveals no membership rows.
BEGIN;
SET LOCAL ROLE workflo_phase1_api;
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
      FROM pg_roles WHERE rolname = 'workflo_phase1_api';
    IF is_super OR can_bypass THEN
        RAISE EXCEPTION 'test API role must not be superuser or BYPASSRLS';
    END IF;
END
$$;

DROP SCHEMA phase1_membership_test CASCADE;
DROP ROLE workflo_phase1_api;
DROP ROLE workflo_phase1_migrator;

\echo 'PASS: migration 002 upgrades and reruns safely; leaves legacy orgs unmapped; constrains creator-only owner bootstrap; and enforces membership RLS.'
