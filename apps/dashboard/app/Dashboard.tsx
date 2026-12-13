"use client";
import {
  useEffect,
  useState,
  useRef,
  type ReactNode,
  type FormEvent,
} from "react";
import Link from "next/link";
import { usePathname, useSearchParams, useRouter } from "next/navigation";
import {
  Activity,
  FolderKanban,
  Users,
  History,
  Settings,
  LayoutDashboard,
  LogOut,
  Layers,
  RefreshCw,
  ChevronRight,
  Inbox,
  ShieldCheck,
  ArrowRight,
  Clock3,
} from "lucide-react";
import type { Membership, SharedProject } from "@/lib/workspace";
import type {
  DispatchAdmission,
  DispatchPolicy,
  DispatchAdmitted,
} from "@/lib/dispatch.generated";
import "./workspace.css";

type Invitation = Membership & { id: string; expires_at: string };
type Pin = { digest: string; policy: DispatchPolicy };
type Entry = {
  id: string;
  actor: string;
  action: string;
  target: string;
  occurred_at: string;
};
type Run = {
  id: string;
  state: string;
  status: string;
  attempt_number: number;
  attempt_id: string;
  commit: string;
  started_at: string;
};
type Detail = Omit<Run, "commit" | "started_at"> & {
  events: {
    id: number;
    kind: string;
    digest: string;
    actor: string;
    occurred_at: string;
    attempt_id: string;
  }[];
  summary_json?: { execution?: string; qa?: string; trust?: string };
};
const pages = [
  ["/", "Overview", LayoutDashboard],
  ["/projects", "Projects", FolderKanban],
  ["/members", "Members", Users],
  ["/runs", "Runs", Activity],
  ["/audit", "Audit", History],
  ["/settings", "Settings", Settings],
] as const;
const root = "/v1/workspaces";
const short = (id: string) => id.slice(0, 8);
const when = (iso: string) =>
  new Date(iso).toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
const message: Record<number, string> = {
  400: "Check your entries.",
  401: "Please sign in again.",
  403: "You do not have permission for this action.",
  404: "Unavailable or access revoked. Refresh your workspace.",
  409: "This conflicts with an existing record. Refresh before trying again.",
  422: "Check the values and formats in the form.",
  429: "Limit reached. Wait before trying again.",
  503: "Workspace service is unavailable. Check server configuration.",
};
let sessionContext = "";
const uncertain =
  "Local view closed. Server sign-out could not be confirmed. Close this browser session.";
function notifyTabs(event = "changed") {
  const channel = new BroadcastChannel("workflo-account");
  channel.postMessage(event);
  channel.close();
}
async function call<T>(
  path: string,
  method = "GET",
  body?: unknown,
  key?: string,
  signal?: AbortSignal
): Promise<T> {
  const res = await fetch("/api/workspace", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Workflo": "workspace",
      "X-Workflo-Context": sessionContext,
    },
    body: JSON.stringify({ path, method, body, key }),
    signal,
    cache: "no-store",
  });
  if (signal?.aborted) throw new Error("Cancelled");
  if (res.status === 401 && path !== "login")
    window.dispatchEvent(
      new CustomEvent("wf-end", { detail: Boolean(sessionContext) })
    );
  if (!res.ok)
    throw new Error(
      path === "login" && [400, 401].includes(res.status)
        ? "Email or password was not accepted."
        : message[res.status] ||
            "Could not confirm the request. Check your connection and refresh."
    );
  if (path === root)
    sessionContext = res.headers.get("x-workflo-context") ?? "";
  const until = Number(res.headers.get("X-Session-Until"));
  if (until)
    window.dispatchEvent(new CustomEvent("wf-until", { detail: until }));
  return res.json();
}
function Alert({ children }: { children: ReactNode }) {
  return <p role="alert">{children}</p>;
}
function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="wf-empty">
      <Inbox size={22} />
      {children}
    </div>
  );
}
function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h2>{title}</h2>
      {children}
    </section>
  );
}
function Load<T>({
  path,
  children,
}: {
  path: string;
  children: (value: T) => ReactNode;
}) {
  const [result, set] = useState<
    { path: string; data: T } | { path: string; error: string }
  >();
  useEffect(() => {
    const c = new AbortController();
    call<T>(path, "GET", undefined, undefined, c.signal)
      .then(data => {
        if (!c.signal.aborted) set({ path, data });
      })
      .catch(error => {
        if (!c.signal.aborted) set({ path, error: error.message });
      });
    return () => c.abort();
  }, [path]);
  if (!result || result.path !== path) return <p role="status">Loading…</p>;
  return "error" in result ? (
    <Alert>{result.error}</Alert>
  ) : (
    children(result.data)
  );
}
function Action({
  label,
  run,
  children,
  confirm,
}: {
  label: string;
  run: (fields: FormData) => Promise<void>;
  children?: ReactNode;
  confirm?: string;
}) {
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy || (confirm && !window.confirm(confirm))) return;
    setBusy(true);
    setError("");
    try {
      await run(new FormData(e.currentTarget));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Request failed.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <form onSubmit={submit}>
      {children}
      <button
        className={confirm ? "wf-danger" : children ? "wf-primary" : ""}
        disabled={busy}
      >
        {busy ? "Working…" : label}
      </button>
      {error && <Alert>{error}</Alert>}
    </form>
  );
}
function Brand() {
  return (
    <div className="wf-brand">
      <Layers size={27} />
      Workflo
    </div>
  );
}
function Login({ notice, done }: { notice: string; done: () => void }) {
  return (
    <div className="wf-login">
      <section>
        <Brand />
        <h1>Sign in</h1>
        <p>Access your shared engineering workspace.</p>
        {notice && <Alert>{notice}</Alert>}
        <Action
          label="Sign in"
          run={async f => {
            await call("login", "POST", Object.fromEntries(f));
            done();
          }}
        >
          <label>
            Work email
            <input name="email" type="email" autoComplete="username" required />
          </label>
          <label>
            Password
            <input
              name="password"
              type="password"
              autoComplete="current-password"
              required
            />
          </label>
        </Action>
      </section>
    </div>
  );
}
export default function Dashboard() {
  const [notice, end] = useState<string | null>(null),
    [revision, refresh] = useState(0);
  useEffect(() => {
    const peer = new BroadcastChannel("workflo-account");
    peer.onmessage = ({ data }) => {
      if (data === "unconfirmed") {
        sessionContext = "";
        end(uncertain);
        return;
      }
      window.location.reload();
    };
    let timer: number;
    function expire(event?: Event) {
      sessionContext = "";
      end(
        event instanceof CustomEvent && !event.detail
          ? ""
          : "Your session ended. Sign in to continue."
      );
    }
    function schedule(e: Event) {
      clearTimeout(timer);
      timer = window.setTimeout(
        expire,
        Math.max(0, (e as CustomEvent<number>).detail - Date.now())
      );
    }
    function restore(e: PageTransitionEvent) {
      if (e.persisted) window.location.reload();
    }
    window.addEventListener("wf-end", expire);
    window.addEventListener("wf-until", schedule);
    window.addEventListener("pageshow", restore);
    return () => {
      clearTimeout(timer);
      peer.close();
      window.removeEventListener("wf-end", expire);
      window.removeEventListener("wf-until", schedule);
      window.removeEventListener("pageshow", restore);
    };
  }, [notice]);
  async function logout() {
    end("Signing out…");
    try {
      await call("logout");
      sessionContext = "";
      notifyTabs();
      window.location.replace("/");
    } catch {
      sessionContext = "";
      notifyTabs("unconfirmed");
      end(uncertain);
    }
  }
  return (
    <div className="wf">
      {notice === "Signing out…" ? (
        <p role="status">{notice}</p>
      ) : notice !== null ? (
        <Login
          notice={notice}
          done={() => {
            sessionContext = "";
            notifyTabs();
            end(null);
            refresh(x => x + 1);
          }}
        />
      ) : (
        <div key={revision}>
          <Load<Membership[]> path={root}>
            {memberships => (
              <Shell
                memberships={memberships}
                logout={logout}
                reload={() => refresh(x => x + 1)}
              />
            )}
          </Load>
        </div>
      )}
    </div>
  );
}

function Shell({
  memberships,
  logout,
  reload,
}: {
  memberships: Membership[];
  logout: () => void;
  reload: () => void;
}) {
  const router = useRouter(),
    params = useSearchParams(),
    page = usePathname();
  const me =
    memberships.find(x => x.org_id === params.get("org")) ?? memberships[0];
  if (!me)
    return (
      <>
        <Empty>No active memberships.</Empty>
        <button onClick={logout}>Sign out</button>
      </>
    );
  const org = me.org_id,
    base = root + "/" + org,
    admin = ["owner", "admin"].includes(me.role);
  const url = (path: string, project = params.get("project")) =>
    path +
    "?org=" +
    org +
    (project ? "&project=" + encodeURIComponent(project) : "");
  const visible = pages.filter(
    ([path]) => admin || !["/members", "/audit"].includes(path)
  );
  const title = visible.find(([path]) => path === page)?.[1];
  return (
    <div className="wf-shell">
      <aside>
        <Brand />
        <label>
          Organization
          <select
            value={org}
            onChange={e => router.replace("/?org=" + e.target.value)}
          >
            {memberships.map(m => (
              <option key={m.org_id} value={m.org_id}>
                {short(m.org_id)} · {m.role}
              </option>
            ))}
          </select>
        </label>
        <nav>
          {visible.map(([path, name, Icon]) => (
            <Link
              key={path}
              href={url(path)}
              aria-current={page === path ? "page" : undefined}
            >
              <Icon size={18} />
              {name}
            </Link>
          ))}
        </nav>
        <button onClick={logout}>
          <LogOut size={17} /> Sign out
        </button>
      </aside>
      <main key={org}>
        <header>
          <div>
            <small>
              Workspace <ChevronRight size={13} /> {short(org)}
            </small>
            <h1>{title ?? "Access denied"}</h1>
          </div>
          <button onClick={reload}>
            <RefreshCw size={15} />
            Refresh
          </button>
        </header>
        {!title ? (
          <Alert>This page requires Owner or Admin access.</Alert>
        ) : (
          <Load<SharedProject[]> path={base + "/projects"}>
            {projects => {
              if (projects.some(p => p.org_id !== org))
                return <Alert>Invalid project scope.</Alert>;
              const selected = params.get("project"),
                p = selected
                  ? projects.find(x => x.id === selected)
                  : projects[0];
              const ctx = { me, base, admin, reload };
              return (
                <>
                  <div className="wf-toolbar">
                    <label>
                      Project
                      <select
                        value={p?.id ?? ""}
                        disabled={!projects.length}
                        onChange={e =>
                          router.replace(url(page, e.target.value))
                        }
                      >
                        {!p && (
                          <option value="">
                            {projects.length
                              ? "Select a project"
                              : "No projects assigned"}
                          </option>
                        )}
                        {projects.map(pr => (
                          <option key={pr.id} value={pr.id}>
                            {pr.name}
                          </option>
                        ))}
                      </select>
                    </label>
                    <span className="wf-badge">{me.role}</span>
                  </div>
                  <div key={p?.id ?? "none"} className="wf-stack">
                    {page === "/" && (
                      <>
                        <div className="wf-stats">
                          <Link href={url("/projects")}>
                            <FolderKanban />
                            Visible projects<strong>{projects.length}</strong>
                          </Link>
                          <Link href={url("/settings")}>
                            <Layers />
                            Organizations<strong>{memberships.length}</strong>
                          </Link>
                          {admin && (
                            <Link href={url("/members")}>
                              <Users />
                              Members
                              <Load<Membership[]> path={base + "/members"}>
                                {rows => <strong>{rows.length}</strong>}
                              </Load>
                            </Link>
                          )}
                        </div>
                        {p && (
                          <Panel title="Project activity">
                            <Runs ctx={ctx} project={p} overview />
                          </Panel>
                        )}
                        {admin && <Audit base={base} compact />}
                      </>
                    )}
                    {page === "/settings" && <Account ctx={ctx} />}
                    {page === "/members" && admin && <Members ctx={ctx} />}
                    {page === "/audit" && admin && <Audit base={base} />}
                    {page === "/projects" && (
                      <Projects ctx={ctx} projects={projects} selected={p} />
                    )}
                    {page === "/runs" && p && <Runs ctx={ctx} project={p} />}
                    {!p && ["/", "/runs"].includes(page) && (
                      <Empty>
                        {selected
                          ? "This project is no longer available. Select another project."
                          : "No visible projects. Create one or request access from an administrator."}
                      </Empty>
                    )}
                  </div>
                </>
              );
            }}
          </Load>
        )}
      </main>
    </div>
  );
}
type Context = {
  me: Membership;
  base: string;
  admin: boolean;
  reload: () => void;
};

function Audit({ base, compact = false }: { base: string; compact?: boolean }) {
  return (
    <Panel title="Organization activity">
      <Load<Entry[]> path={base + "/audit"}>
        {rows =>
          rows.length ? (
            rows.slice(0, compact ? 5 : 100).map(row => (
              <div className="wf-row" key={row.id}>
                <History size={16} />
                <div>
                  <b>{row.action}</b>
                  <small>
                    {row.target} · by {short(row.actor)}
                  </small>
                </div>
                <time>{when(row.occurred_at)}</time>
              </div>
            ))
          ) : (
            <Empty>No recorded activity.</Empty>
          )
        }
      </Load>
    </Panel>
  );
}
function Account({ ctx }: { ctx: Context }) {
  return (
    <>
      <Panel title="Account">
        <p>Account UUID</p>
        <code>{ctx.me.user_id}</code>
        <p>Current organization</p>
        <code>{ctx.me.org_id}</code>
      </Panel>
      <Panel title="Invitation inbox">
        <Load<Invitation[]> path={root + "/invitations"}>
          {rows =>
            rows.length ? (
              rows.map(i => (
                <div className="wf-row" key={i.id}>
                  <div>
                    {i.org_id}
                    <small>
                      {i.role} · Expires {when(i.expires_at)}
                    </small>
                  </div>
                  <Action
                    label="Accept"
                    run={async () => {
                      await call(
                        root + "/invitations/" + i.id + "/accept",
                        "POST"
                      );
                      ctx.reload();
                    }}
                  />
                </div>
              ))
            ) : (
              <Empty>No pending invitations.</Empty>
            )
          }
        </Load>
      </Panel>
    </>
  );
}
function Members({ ctx }: { ctx: Context }) {
  const { base, me, reload } = ctx,
    invites = base + "/invitations";
  const canRemove = (m: Membership) =>
    m.role !== "owner" && (m.role !== "admin" || me.role === "owner");
  return (
    <>
      <Panel title="Invite a member">
        <p>
          Use the account UUID shown in Settings. Invitations appear in Workflo
          for 48 hours. No email is sent.
        </p>
        <Action
          label="Send invitation"
          run={async f => {
            await call(invites, "POST", Object.fromEntries(f));
            reload();
          }}
        >
          <label>
            Account UUID
            <input
              name="user_id"
              required
              placeholder="Existing Workflo account"
            />
          </label>
          <label>
            Role
            <select name="role">
              {[
                "reviewer",
                "developer",
                "lead",
                ...(me.role === "owner" ? ["admin"] : []),
              ].map(r => (
                <option key={r}>{r}</option>
              ))}
            </select>
          </label>
        </Action>
      </Panel>
      <Panel title="Pending invitations">
        <Load<Invitation[]> path={invites}>
          {rows =>
            rows.length ? (
              rows.map(i => (
                <div className="wf-row" key={i.id}>
                  <div>
                    {i.user_id}
                    <small>
                      {i.role} · Expires {when(i.expires_at)}
                    </small>
                  </div>
                  {canRemove(i) && (
                    <Action
                      label="Cancel invitation"
                      confirm="Cancel this invitation?"
                      run={async () => {
                        await call(invites + "/" + i.id, "DELETE");
                        reload();
                      }}
                    />
                  )}
                </div>
              ))
            ) : (
              <Empty>No open invitations.</Empty>
            )
          }
        </Load>
      </Panel>
      <Panel title="Organization members">
        <Load<Membership[]> path={base + "/members"}>
          {rows =>
            rows.map(m => (
              <div className="wf-row" key={m.user_id}>
                <div>
                  {m.user_id}
                  {m.user_id === me.user_id ? " (you)" : ""}
                </div>
                <span className="wf-badge">{m.role}</span>
                {canRemove(m) && (
                  <Action
                    label="Remove"
                    confirm="Remove this member and their project access?"
                    run={async () => {
                      await call(base + "/members/" + m.user_id, "DELETE");
                      reload();
                    }}
                  />
                )}
              </div>
            ))
          }
        </Load>
      </Panel>
    </>
  );
}
function policyUrl(ctx: Context, p: SharedProject) {
  return "/v2/projects/" + p.id + "/policy?org=" + ctx.me.org_id;
}
function Projects({
  ctx,
  projects,
  selected: p,
}: {
  ctx: Context;
  projects: SharedProject[];
  selected?: SharedProject;
}) {
  const { admin, base, reload } = ctx,
    path = base + "/projects",
    grants = path + "/" + p?.id + "/members";
  return (
    <>
      <Panel title="Visible projects">
        {admin && (
          <Action
            label="Create project"
            run={async f => {
              await call(path, "POST", Object.fromEntries(f));
              reload();
            }}
          >
            <label>
              Project name
              <input name="name" maxLength={160} required />
            </label>
          </Action>
        )}
        {projects.length ? (
          projects.map(x => (
            <Link
              className="wf-row"
              key={x.id}
              href={"/projects?org=" + x.org_id + "&project=" + x.id}
            >
              <FolderKanban size={17} />
              <div>
                <b>{x.name}</b>
                <small>{x.id}</small>
              </div>
              {p === x ? "Selected" : <ChevronRight size={17} />}
            </Link>
          ))
        ) : (
          <Empty>No visible projects.</Empty>
        )}
      </Panel>
      {p && (
        <Panel title={p.name + " · Dispatch policy"}>
          <Load<Pin | null> path={policyUrl(ctx, p)}>
            {pin =>
              pin ? (
                <>
                  <b>{pin.policy.repository}</b>
                  <p>
                    {pin.policy.profile} · Queue limit {pin.policy.queue_limit}{" "}
                    · {pin.policy.timeout_seconds}s timeout
                  </p>
                  <details className="wf-proof">
                    <summary>Inspect pinned policy</summary>
                    <dl>
                      <dt>Policy digest</dt><dd><code>{pin.digest}</code></dd>
                      <dt>Image digest</dt><dd><code>{pin.policy.image}</code></dd>
                      <dt>Runner pool</dt><dd><code>{pin.policy.pool}</code></dd>
                    </dl>
                  </details>
                  <Link href={`/runs?org=${ctx.me.org_id}&project=${p.id}`}>
                    {ctx.me.role === "developer" ? "Submit a change" : "View project runs"} <ArrowRight size={14} />
                  </Link>
                </>
              ) : admin ? (
                <>
                  <p>
                    The first policy is immutable. Confirm the approved
                    repository, image and runner pool before saving.
                  </p>
                  <Action
                    label="Pin policy"
                    confirm="Permanently pin this dispatch policy?"
                    run={async f => {
                      await call(policyUrl(ctx, p), "PUT", {
                        ...Object.fromEntries(f),
                        schema_version: "2",
                        profile: "python-pytest@1.0.0",
                        timeout_seconds: Number(f.get("timeout_seconds")),
                        queue_limit: Number(f.get("queue_limit")),
                      });
                      reload();
                    }}
                  >
                    <label>
                      Repository
                      <input
                        name="repository"
                        placeholder="owner/repository"
                        pattern="[A-Za-z0-9][A-Za-z0-9\-]{0,38}/[A-Za-z0-9][A-Za-z0-9._\-]{0,99}"
                        required
                      />
                    </label>
                    <label>
                      Image digest
                      <input name="image" pattern="sha256:[a-f0-9]{64}" placeholder="sha256:…" required />
                    </label>
                    <label>
                      Pool UUID
                      <input name="pool" pattern="[a-fA-F0-9]{8}(-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}" required />
                    </label>
                    <label>
                      Queue limit
                      <input
                        name="queue_limit"
                        type="number"
                        min={1}
                        max={500}
                        required
                      />
                    </label>
                    <label>
                      Timeout in seconds
                      <input
                        name="timeout_seconds"
                        type="number"
                        min={1}
                        max={900}
                        required
                      />
                    </label>
                  </Action>
                </>
              ) : (
                <Empty>Waiting for an administrator to pin the policy.</Empty>
              )
            }
          </Load>
        </Panel>
      )}
      {admin && p && (
        <Panel title={p.name + " · Project access"}>
          <p>Owners and admins have organization-wide access.</p>
          <Load<Membership[]> path={base + "/members"}>
            {members => (
              <Load<Membership[]> path={grants}>
                {assigned => {
                  const rows = members.filter(
                    m => !["admin", "owner"].includes(m.role)
                  );
                  return rows.length ? (
                    rows.map(m => {
                      const has = assigned.some(x => x.user_id === m.user_id);
                      return (
                        <div className="wf-row" key={m.user_id}>
                          <div>
                            {m.user_id}
                            <small>
                              {m.role} · {has ? "Assigned" : "No grant"}
                            </small>
                          </div>
                          <Action
                            label={has ? "Revoke" : "Grant"}
                            confirm={has ? "Revoke project access?" : undefined}
                            run={async () => {
                              await call(
                                grants + "/" + m.user_id,
                                has ? "DELETE" : "PUT"
                              );
                              reload();
                            }}
                          />
                        </div>
                      );
                    })
                  ) : (
                    <Empty>No members require explicit grants.</Empty>
                  );
                }}
              </Load>
            )}
          </Load>
        </Panel>
      )}
    </>
  );
}
const states: Record<string, string> = {
  ready: "Admitted · queued",
  leased: "Lease issued",
  stopping: "Awaiting teardown",
  lost: "Lease lost",
  closed: "Closed",
};
function Submit({
  ctx,
  project,
  pin,
  open,
}: {
  ctx: Context;
  project: SharedProject;
  pin: Pin;
  open: (id: string) => void;
}) {
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  const pending = useRef<{ commit: string; key: string } | null>(null);
  return (
    <>
      <p>
        {pin.policy.repository} · {pin.policy.profile}
      </p>
      <details className="wf-proof">
        <summary>Review submission policy</summary>
        <code>{pin.digest}</code>
        <p>Timeout {pin.policy.timeout_seconds}s · Queue limit {pin.policy.queue_limit}</p>
      </details>
      <p>Use the full Git SHA. Admission records this revision without verifying its contents.</p>
      <Action
        label="Submit run"
        run={async f => {
          const commit = String(f.get("commit"));
          if (pending.current?.commit !== commit)
            pending.current = { commit, key: crypto.randomUUID() };
          const { profile, pool, repository } = pin.policy;
          const body: DispatchAdmission = {
            schema_version: "2",
            commit,
            project_id: project.id,
            repository,
            profile,
            pool,
            policy_digest: pin.digest,
          };
          const reply = await call<DispatchAdmitted>(
            "/v2/runs?org=" + ctx.me.org_id,
            "POST",
            body,
            pending.current.key
          );
          pending.current = null;
          if (mounted.current) open(reply.run_id);
        }}
      >
        <label>
          Full commit SHA
          <input
            required
            name="commit"
            pattern="(?!0{40})[a-f0-9]{40}"
            placeholder="40 lowercase hexadecimal characters"
          />
        </label>
      </Action>
    </>
  );
}
function RecordExport({ run, project, ctx, query, offset }: {
  run: Detail; project: SharedProject; ctx: Context; query: string; offset: string;
}) {
  return (
    <Load<{ items: Run[] }> path={`/v2/runs?${query}&limit=20&offset=${offset}`}>
      {history => {
        const row = history.items.find(item => item.id === run.id);
        if (!row || row.attempt_id !== run.attempt_id || row.state !== run.state)
          return <Empty>History changed. Reopen this run from its current history page to export.</Empty>;
        return (
          <Load<Pin | null> path={policyUrl(ctx, project)}>
            {pin => {
              if (!pin) return <Empty>Policy unavailable. Export is disabled.</Empty>;
              const record = {
                format: "workflo.admission.v1", run_id: run.id,
                project_id: project.id, commit: row.commit, policy: pin.policy,
                policy_digest: pin.digest, attempt_id: run.attempt_id,
                attempt_number: run.attempt_number, state: run.state,
                events: run.events.map(({ kind, attempt_id, digest, occurred_at }) =>
                  ({ kind, attempt_id, digest, occurred_at })),
                receipt: null, trust: "unverified",
              };
              return (
                <div className="wf-source">
                  <b>{pin.policy.repository}</b>
                  <code>{row.commit}</code>
                  <small>Policy digest</small><code>{pin.digest}</code>
                  <button onClick={() => {
                    const file = new Blob([JSON.stringify(record, null, 2)], {type: "application/json"});
                    const a = document.createElement("a");
                    a.href = URL.createObjectURL(file);
                    a.download = `workflo-${run.id}.json`;
                    a.click();
                    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
                  }}>Export admission record</button>
                  <small>Unsigned JSON · Up to 100 latest protocol events · No receipt</small>
                </div>
              );
            }}
          </Load>
        );
      }}
    </Load>
  );
}

function Runs({
  ctx,
  project,
  overview = false,
}: {
  ctx: Context;
  project: SharedProject;
  overview?: boolean;
}) {
  const [offset, move] = useState(0),
    [filter, choose] = useState("");
  const query = "org=" + ctx.me.org_id + "&project=" + project.id;
  const params = useSearchParams(),
    router = useRouter();
  const id = params.get("run"),
    link = "/runs?" + query;
  if (id && !overview)
    return (
      <Panel title="Run timeline">
        <Link href={link}>← Run history</Link>
        <Load<Detail> path={"/v2/runs/" + encodeURIComponent(id) + "?" + query}>
          {run => (
            <>
              <p>
                <code>{run.id}</code>
              </p>
              <b>
                {states[run.state] ?? run.state} · Attempt {run.attempt_number}
              </b>
              <div className="wf-outcomes">
                <div>Execution<strong>{run.state === "ready" ? "Queued" : run.summary_json?.execution ?? "Unconfirmed"}</strong></div>
                <div>QA<strong>{run.summary_json?.qa ?? "Not evaluated"}</strong></div>
                <div>Trust<strong>Unverified</strong></div>
                <div>Receipt<strong>Unavailable</strong></div>
              </div>
              <p>{run.state === "ready" ? "Waiting for a runner to claim this attempt. No test result is available for it." : "Protocol status only. Application execution and isolation are unverified."}</p>
              <RecordExport run={run} project={project} ctx={ctx} query={query}
                offset={/^[0-9]{1,9}$/.test(params.get("offset") ?? "") ? params.get("offset")! : "0"} />
              <h2>Protocol events</h2>
              {run.events.map(e => (
                <div className="wf-row" key={e.id}>
                  <Clock3 size={16} />
                  <div>
                    <b>{e.kind}</b>
                    <details className="wf-proof"><summary>Event digest</summary><code>{e.digest}</code></details>
                    <small>
                      Attempt {short(e.attempt_id)} · {e.actor}
                    </small>
                  </div>
                  <time>{when(e.occurred_at)}</time>
                </div>
              ))}
            </>
          )}
        </Load>
      </Panel>
    );
  const list = (
    <Load<{ items: Run[]; has_more: boolean }>
      path={"/v2/runs?" + query + "&limit=20&offset=" + offset}
    >
      {data => {
        const rows = data.items
          .filter(r => !filter || r.state === filter)
          .slice(0, overview ? 5 : 20);
        return (
          <>
            {!overview && (
              <label>
                State on this page
                <select value={filter} onChange={e => choose(e.target.value)}>
                  <option value="">All states</option>
                  {Object.entries(states).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {rows.length ? (
              <div className="wf-table">
                <table>
                  <thead>
                    <tr>
                      <th>Run</th>
                      <th>Commit</th>
                      <th>Queue state</th>
                      <th>Submitted</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map(r => (
                      <tr key={r.id}>
                        <td>
                          <Link href={link + "&run=" + r.id + "&offset=" + offset}>
                            {short(r.id)}
                          </Link>
                        </td>
                        <td>
                          <code>{short(r.commit)}</code>
                        </td>
                        <td>
                          <span className="wf-badge">
                            {states[r.state] ?? r.state}
                          </span>
                        </td>
                        <td>{when(r.started_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <Empty>
                {filter
                  ? "No matching runs on this page."
                  : "No runs on this page."}
              </Empty>
            )}
            {overview ? (
              <Link href={link}>
                View runs <ArrowRight size={14} />
              </Link>
            ) : (
              <div className="wf-row">
                <button disabled={!offset} onClick={() => move(offset - 20)}>
                  Previous
                </button>
                Page {1 + offset / 20}
                <button
                  disabled={!data.has_more}
                  onClick={() => move(offset + 20)}
                >
                  Next
                </button>
              </div>
            )}
          </>
        );
      }}
    </Load>
  );
  return overview ? (
    list
  ) : (
    <>
      <div className="wf-note">
        <ShieldCheck size={18} />
        Admission records a request. Application testing and KVM isolation
        remain unverified.
      </div>
      {ctx.me.role === "developer" && (
        <Panel title="New run">
          <Load<Pin | null> path={policyUrl(ctx, project)}>
            {pin =>
              pin ? (
                <Submit
                  ctx={ctx}
                  project={project}
                  pin={pin}
                  open={run => router.push(link + "&run=" + run)}
                />
              ) : (
                <Empty>Ask an administrator to pin a policy first.</Empty>
              )
            }
          </Load>
        </Panel>
      )}
      <Panel title="Run history">{list}</Panel>
    </>
  );
}
