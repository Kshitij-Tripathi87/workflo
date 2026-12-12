ALTER TABLE projects ADD CONSTRAINT projects_org_identity UNIQUE (org_id,id);
CREATE TABLE organization_memberships (
 org_id varchar(36) REFERENCES organizations ON DELETE CASCADE,
 user_id varchar(36) REFERENCES users ON DELETE CASCADE,
 role text NOT NULL CHECK(role IN ('owner','admin','lead','developer','reviewer')),
 PRIMARY KEY(org_id,user_id)
);
-- Only unambiguous original single-user workspaces gain an owner.
INSERT INTO organization_memberships
 SELECT org_id,min(id),'owner' FROM users WHERE org_id IS NOT NULL
 GROUP BY org_id HAVING count(*)=1;

CREATE TABLE project_memberships (
 org_id varchar(36), project_id varchar(36), user_id varchar(36),
 PRIMARY KEY(org_id,project_id,user_id),
 FOREIGN KEY(org_id,project_id) REFERENCES projects(org_id,id) ON DELETE CASCADE,
 FOREIGN KEY(org_id,user_id) REFERENCES organization_memberships ON DELETE CASCADE
);
CREATE TABLE workspace_invitations (
 id uuid PRIMARY KEY, org_id varchar(36) NOT NULL REFERENCES organizations ON DELETE CASCADE,
 user_id varchar(36) NOT NULL REFERENCES users ON DELETE CASCADE,
 role text NOT NULL CHECK(role IN ('admin','lead','developer','reviewer')),
 issuer varchar(36) NOT NULL,
 expires_at timestamptz NOT NULL DEFAULT now()+interval '48 hours',
 UNIQUE(org_id,user_id)
);
CREATE TABLE workspace_audit (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), org_id varchar(36) NOT NULL,
 actor varchar(36) NOT NULL, action text NOT NULL, target text NOT NULL,
 occurred_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE FUNCTION wf_actor() RETURNS text LANGUAGE sql STABLE AS $$
 SELECT nullif(current_setting('app.workspace_actor',true),'')
$$;
CREATE FUNCTION wf_org() RETURNS text LANGUAGE sql STABLE AS $$
 SELECT nullif(current_setting('app.workspace_org',true),'')
$$;
ALTER TABLE organization_memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE organization_memberships FORCE ROW LEVEL SECURITY;
CREATE POLICY roster_read ON organization_memberships FOR SELECT
 USING (org_id=wf_org() OR (wf_org() IS NULL AND user_id=wf_actor()));
CREATE POLICY roster_write ON organization_memberships FOR INSERT WITH CHECK (org_id=wf_org());
CREATE POLICY roster_remove ON organization_memberships FOR DELETE USING (org_id=wf_org() AND role<>'owner');
CREATE FUNCTION wf_role() RETURNS text LANGUAGE sql STABLE AS $$
 SELECT role FROM organization_memberships WHERE org_id=wf_org() AND user_id=wf_actor()
$$;
ALTER TABLE project_memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE project_memberships FORCE ROW LEVEL SECURITY;
CREATE POLICY project_grants ON project_memberships
 USING (org_id=wf_org() AND (user_id=wf_actor() OR wf_role() IN ('owner','admin')))
 WITH CHECK(org_id=wf_org() AND wf_role() IN ('owner','admin'));
CREATE POLICY workspace_visible ON projects FOR SELECT
 USING(org_id=wf_org() AND (wf_role() IN ('owner','admin') OR EXISTS(
  SELECT 1 FROM project_memberships pm WHERE pm.org_id=projects.org_id
  AND pm.project_id=projects.id AND pm.user_id=wf_actor())));
CREATE POLICY workspace_create ON projects FOR INSERT
 WITH CHECK(org_id=wf_org() AND wf_role() IN ('owner','admin'));
ALTER TABLE workspace_invitations ENABLE ROW LEVEL SECURITY;
ALTER TABLE workspace_invitations FORCE ROW LEVEL SECURITY;
CREATE POLICY invitation_read ON workspace_invitations FOR SELECT
 USING ((org_id=wf_org() AND wf_role() IN ('owner','admin')) OR
        (user_id=wf_actor() AND (wf_org() IS NULL OR wf_org()=org_id)));
CREATE POLICY invitation_create ON workspace_invitations FOR INSERT
 WITH CHECK(org_id=wf_org() AND issuer=wf_actor() AND wf_role() IN ('owner','admin'));
CREATE POLICY invitation_delete ON workspace_invitations FOR DELETE
 USING (org_id=wf_org() AND (user_id=wf_actor() OR wf_role() IN ('owner','admin')));
ALTER TABLE workspace_audit ENABLE ROW LEVEL SECURITY;
ALTER TABLE workspace_audit FORCE ROW LEVEL SECURITY;
CREATE POLICY activity_read ON workspace_audit FOR SELECT
 USING(org_id=wf_org() AND wf_role() IN ('owner','admin'));
CREATE POLICY activity_append ON workspace_audit FOR INSERT
 WITH CHECK(org_id=wf_org() AND actor=wf_actor() AND wf_role() IS NOT NULL);

ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE users FORCE ROW LEVEL SECURITY;
CREATE POLICY own_account ON users
 USING(id=wf_actor() OR email=nullif(current_setting('app.login_email',true),''))
 WITH CHECK(id=wf_actor() OR email=nullif(current_setting('app.login_email',true),''));
ALTER TABLE organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE organizations FORCE ROW LEVEL SECURITY;
CREATE POLICY org_read ON organizations FOR SELECT
 USING(EXISTS(SELECT 1 FROM organization_memberships m
 WHERE m.org_id=organizations.id AND m.user_id=wf_actor()));
CREATE POLICY org_create ON organizations FOR INSERT WITH CHECK(true);
CREATE POLICY org_delete ON organizations FOR DELETE USING(id=wf_org() AND wf_role()='owner');
