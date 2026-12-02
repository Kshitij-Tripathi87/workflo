-- Fresh, ephemeral CI cluster only. These public fixture passwords are never
-- production credentials; this file is not a production migration.
\set ON_ERROR_STOP on
CREATE ROLE workflo_owner LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD 'ci-owner';
CREATE ROLE workflo_runtime LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD 'ci-runtime';
CREATE DATABASE workflo_rls_ci OWNER workflo_owner;
REVOKE ALL ON DATABASE workflo_rls_ci FROM PUBLIC;
GRANT CONNECT ON DATABASE workflo_rls_ci TO workflo_owner, workflo_runtime;
\connect workflo_rls_ci
GRANT USAGE ON SCHEMA public TO workflo_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE workflo_owner IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO workflo_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE workflo_owner IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO workflo_runtime;
