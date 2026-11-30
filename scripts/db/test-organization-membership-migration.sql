\set ON_ERROR_STOP on

-- Disposable PostgreSQL acceptance test for migration 002.
-- Run only against a throwaway database; the script creates and drops roles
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

-- Build the immediately pre-migration baseline, not SQLAlchemy create_all().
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

-- The migration must upgrade this schema and must be safe to re-run.
SET ROLE workflo_phase1_migrator;
\ir ../../apps/control-plane/db/migrations/002_organization_memberships.sql
\ir ../../apps/control-plane/db/migrations/002_organization_memberships.sql
RESET ROLE;

-- Legacy org/user links must NOT be silently promoted to membership/owner.
INSERT INTO organizations(id, name) VALUES ('org-a', 'Legacy Org A');
INSERT INTO projects(id, org_id) VALUES ('project-a', 'org-a');
INSERT INTO users(id, org_id, project_id)
VALUES ('user-a', 'org-a', 'project-a'), ('user-b', 'org-a', 'project-a');

DO $$
DECLARE
    row_count BIGINT;
    rls_enabled BOOLEAN;
    rls_forced BOOLEAN;
    policy_count BIGINT;
BEGIN
    SELECT COUNT(*) INTO row_count FROM organization_memberships;
    IF row_count <> 0 THEN
        RAISE EXCEPTION 'migration unexpectedly backfilled % memberships', row_count;
    END IF;

    SELECT relrowsecurity, relforcerowsecurity
      INTO rls_enabled, rls_forced
      FROM pg_class
     WHERE oid = 'organization_memberships'::regclass;
    IF NOT rls_enabled OR NOT rls_forced THEN
        RAISE EXCEPTION 'organization_memberships must have ENABLE and FORCE ROW LEVEL SECURITY';
    END IF;

    SELECT COUNT(*) INTO policy_count
      FROM pg_policies
     WHERE schemaname = current_schema()
       AND tablename = 'organization_memberships'
       AND policyname IN ('membership_user_select', 'membership_user_isolation');
    IF policy_count <> 2 THEN
        RAISE EXCEPTION 'expected both permissive and restrictive membership policies, found %', policy_count;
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
END
$$;

-- Insert approved test mappings as the database administrator, then grant the
-- API role SELECT only. The role is not owner, superuser, or BYPASSRLS.
INSERT INTO organization_memberships
    (id, organization_id, user_id, role, status, created_at)
VALUES
    ('membership-a', 'org-a', 'user-a', 'owner', 'active', CURRENT_TIMESTAMP),
    ('membership-b', 'org-a', 'user-b', 'viewer', 'active', CURRENT_TIMESTAMP);

GRANT USAGE ON SCHEMA phase1_membership_test TO workflo_phase1_api;
GRANT SELECT ON organization_memberships TO workflo_phase1_api;

-- Duplicate membership must fail at the unique constraint.
DO $$
BEGIN
    BEGIN
        INSERT INTO organization_memberships
            (id, organization_id, user_id, role, status, created_at)
        VALUES
            ('membership-a-duplicate', 'org-a', 'user-a', 'viewer', 'active', CURRENT_TIMESTAMP);
        RAISE EXCEPTION 'duplicate organization/user membership unexpectedly succeeded';
    EXCEPTION WHEN unique_violation THEN
        NULL;
    END;
END
$$;

-- Invalid organization/user references must fail at the foreign keys.
DO $$
BEGIN
    BEGIN
        INSERT INTO organization_memberships
            (id, organization_id, user_id, role, status, created_at)
        VALUES
            ('membership-invalid-org', 'missing-org', 'user-a', 'viewer', 'active', CURRENT_TIMESTAMP);
        RAISE EXCEPTION 'invalid organization FK unexpectedly succeeded';
    EXCEPTION WHEN foreign_key_violation THEN
        NULL;
    END;
END
$$;

-- Under a non-owner, non-superuser, non-BYPASSRLS role, a user sees only
-- their own membership. FORCE RLS must apply even if the role owns no table.
BEGIN;
SET LOCAL ROLE workflo_phase1_api;
SELECT set_config('app.current_user_id', 'user-a', true);
DO $$
DECLARE visible_count BIGINT;
BEGIN
    SELECT COUNT(*) INTO visible_count FROM organization_memberships;
    IF visible_count <> 1 THEN
        RAISE EXCEPTION 'user-a should see exactly one membership, saw %', visible_count;
    END IF;
END
$$;
ROLLBACK;

-- An unset identity context sees no memberships. The API role has no write
-- privileges, and RLS policies provide no application INSERT/UPDATE/DELETE.
BEGIN;
SET LOCAL ROLE workflo_phase1_api;
DO $$
DECLARE visible_count BIGINT;
BEGIN
    SELECT COUNT(*) INTO visible_count FROM organization_memberships;
    IF visible_count <> 0 THEN
        RAISE EXCEPTION 'missing user context exposed % memberships', visible_count;
    END IF;
    IF has_table_privilege(current_user, 'organization_memberships', 'INSERT')
       OR has_table_privilege(current_user, 'organization_memberships', 'UPDATE')
       OR has_table_privilege(current_user, 'organization_memberships', 'DELETE') THEN
        RAISE EXCEPTION 'API role unexpectedly has membership write privileges';
    END IF;
END
$$;
ROLLBACK;

-- Runtime role posture expected by verify_production_database().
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

\echo 'PASS: migration 002 upgrades a legacy schema, reruns safely, preserves owner review, and enforces membership RLS/constraints.'
