/** A selector is never authority. The server checks the session and membership on each call. */
export type WorkspaceRole = "owner" | "admin" | "lead" | "developer" | "reviewer";
export type Membership = Readonly<{ org_id: string; user_id: string; role: WorkspaceRole }>;
export type SharedProject = Readonly<{ org_id: string; id: string; name: string }>;
export type Workspace = Readonly<{
  revision: number;
  membership: Membership | null;
  projects: readonly SharedProject[];
}>;

export const initialWorkspace: Workspace = { revision: 0, membership: null, projects: [] };

export function switchWorkspace(state: Workspace, membership: Membership | null): Workspace {
  return { revision: state.revision + 1, membership, projects: [] };
}

export function receiveProjects(state: Workspace, revision: number, projects: readonly SharedProject[]): Workspace {
  if (revision !== state.revision || !state.membership) return state;
  const org = state.membership.org_id;
  if (projects.some(project => project.org_id !== org)) return switchWorkspace(state, null);
  return { ...state, projects };
}
