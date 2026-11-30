-- Synthetic previous-schema fixture used only to syntax/invariant-test the
-- read-only organization membership backfill audit query in CI.
-- This is deliberately not a migration and is not representative production data.

CREATE TABLE organizations (
    id varchar(36) PRIMARY KEY,
    name varchar(255) NOT NULL
);

CREATE TABLE projects (
    id varchar(36) PRIMARY KEY,
    org_id varchar(36) NOT NULL REFERENCES organizations(id),
    name varchar(255) NOT NULL
);

CREATE TABLE users (
    id varchar(36) PRIMARY KEY,
    org_id varchar(36) NULL REFERENCES organizations(id),
    project_id varchar(36) NULL REFERENCES projects(id)
);

INSERT INTO organizations (id, name) VALUES
    ('org-a', 'Two linked users'),
    ('org-b', 'One linked user'),
    ('org-c', 'No linked users');

INSERT INTO projects (id, org_id, name) VALUES
    ('project-a', 'org-a', 'A project'),
    ('project-b', 'org-b', 'B project');

INSERT INTO users (id, org_id, project_id) VALUES
    ('user-a1', 'org-a', 'project-a'),
    ('user-a2', 'org-a', NULL),
    -- Intentionally points to a project in another organization. The legacy
    -- FK shape allows this; the audit must surface it for manual resolution.
    ('user-b1', 'org-b', 'project-a'),
    ('user-no-org', NULL, NULL);
