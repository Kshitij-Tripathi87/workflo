"use client";
import { useState, useEffect, useRef, ReactNode } from "react";
import {
  QueryClient,
  QueryClientProvider,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  LayoutDashboard,
  FolderGit2,
  ShieldCheck,
  PlayCircle,
  FileCheck2,
  Server,
  Cpu,
  Settings,
  Menu,
  ArrowRight,
  Plus,
  RefreshCw,
  Boxes,
  ChevronRight,
  Download,
} from "lucide-react";
import { api, State, Run, Project, Detail } from "../lib/preview";
import "./preview.css";

const pages = [
  "Overview",
  "Projects",
  "Manifest verification",
  "Runs & Executions",
  "Evidence & Receipts",
  "Runners & Environments",
  "AI & Agents",
  "Settings",
];
const icons = [
  LayoutDashboard,
  FolderGit2,
  ShieldCheck,
  PlayCircle,
  FileCheck2,
  Server,
  Cpu,
  Settings,
];
const date = (s: string) => new Date(s).toLocaleString();
const active = (r: Run) => ["Running", "Queued"].includes(r.state);
function Tag({ value }: { value: string }) {
  return (
    <span className="wf-tag" data-value={value}>
      {value}
    </span>
  );
}
function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="wf-card">
      <h2>{title}</h2>
      {children}
    </section>
  );
}
function Home() {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: { retry: false, refetchOnWindowFocus: false },
        },
      })
  );
  const [ready, setReady] = useState(false);
  const started = useRef(false);
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    const ticket = new URLSearchParams(location.hash.slice(1)).get("ticket");
    history.replaceState(null, "", "/");
    async function connect() {
      if (ticket) {
        sessionStorage.removeItem("wf-session");
        const response = await fetch("/v2/preview/session", {
          method: "POST", headers: { Authorization: "Bearer " + ticket },
          body: "{}", signal: AbortSignal.timeout(10000)
        });
        if (response.ok) {
          const result = await response.json();
          sessionStorage.setItem("wf-session", result.session);
        }
      }
    }
    void connect().catch(() => sessionStorage.removeItem("wf-session")).finally(() => setReady(true));
  }, []);
  return (
    <QueryClientProvider client={client}>
      {ready ? <Console /> : <p>Opening Workflo…</p>}
    </QueryClientProvider>
  );
}
export default Home;

function Console() {
  const client = useQueryClient();
  const [page, setPage] = useState(0),
    [menu, toggle] = useState(false),
    [selected, select] = useState(""),
    [uid, inspect] = useState(""),
    [offset, move] = useState(0),
    [term, search] = useState(""),
    [filter, limit] = useState(""),
    [error, report] = useState(""),
    [busy, wait] = useState(false);
  const retry = useRef({ body: "", key: "" });
  const state = useQuery({
    queryKey: ["state", offset],
    queryFn: () => api<State>("state?offset=" + offset),
    refetchInterval: q => (q.state.data?.runs.some(active) ? 2000 : 30000),
  });
  const detail = useQuery({
    queryKey: ["run", uid],
    queryFn: () => api<Detail>("runs/" + uid),
    enabled: !!uid,
    refetchInterval: q =>
      q.state.data && active(q.state.data.payload) ? 1500 : false,
  });
  const data = state.data;
  function go(i: number, id = "") {
    setPage(i);
    toggle(false);
    inspect(id);
    search("");
    limit("");
    move(0);
    report("");
    window.scrollTo(0, 0);
  }
  function open(p: Project, i: number) {
    select(p.id);
    go(i);
  }
  async function submit(
    url: string,
    body: unknown,
    next: number,
    method = "POST"
  ) {
    wait(true);
    report("");
    try {
      const result = await api<{ id: string }>(url, body, method);
      if (url === "projects") select(result.id);
      await client.invalidateQueries({ queryKey: ["state"] });
      go(next, url === "runs" ? result.id : "");
      retry.current = { body: "", key: "" };
    } catch (e) {
      report(String(e));
    } finally {
      wait(false);
    }
  }
  const p =
    data?.projects.find(x => x.id === selected) ??
    data?.projects.find(x => !x.archived) ??
    data?.projects[0];
  const source = data?.repositories.find(x => x.id === p?.repository);
  const runs = data?.runs ?? [];
  const row = (r: Run) => (
    <button
      className="wf-row"
      key={r.id}
      onClick={() => go(page === 4 ? 4 : 3, r.id)}
    >
      <span>
        <b>{r.name}</b>
        <small>
          {r.commit.slice(0, 10)} · Policy v{r.snapshot.version}
        </small>
      </span>
      <Tag value={r.state} />
      <Tag value={r.qa} />
      <small>{date(r.events[0].at)}</small>
      <ChevronRight size={16} />
    </button>
  );
  const list = (items: Run[]) =>
    items.length ? (
      <>
        <div className="wf-row wf-head">
          <span>Project / Commit</span>
          <span>Execution</span>
          <span>Manifest</span>
          <span>Submitted</span>
        </div>
        {items.map(row)}
      </>
    ) : (
      <p>No matching runs. Choose manifest verification to check a saved policy.</p>
    );
  const picker = (
    <label>
      Project
      <select value={p?.id ?? ""} onChange={e => select(e.target.value)}>
        {data?.projects.map(x => (
          <option key={x.id} value={x.id}>
            {x.name}
            {x.archived ? " · Archived" : ""}
          </option>
        ))}
      </select>
    </label>
  );
  const action = (i: number, label: string) => (
    <button className="wf-primary" onClick={() => go(i)}>
      {label}
      <ArrowRight size={16} />
    </button>
  );
  const counts = data?.counts ?? {};
  const current = detail.data?.payload;
  return (
    <div className="wf">
      <aside className={menu ? "visible" : ""}>
        <strong>
          <Boxes size={30} /> Workflo
        </strong>
        <small>WORKSPACE</small>
        {pages.map((title, i) => {
          const Icon = icons[i];
          return (
            <button
              key={title}
              aria-current={page === i ? "page" : undefined}
              onClick={() => go(i)}
            >
              <Icon size={18} />
              {title}
            </button>
          );
        })}
        <footer>
          <b>
            {state.isError
              ? "Disconnected"
              : data
                ? "● Connected"
                : "Connecting…"}
          </b>
          <small>Local workspace · Preview 1</small>
        </footer>
      </aside>
      <div className="wf-main">
        <header>
          <button
            className="mobile"
            aria-label="Toggle navigation"
            onClick={() => toggle(!menu)}
          >
            <Menu size={20} />
          </button>
          Workspace <ChevronRight size={15} /> <b>{pages[page]}</b>
          <button
            aria-label="Refresh"
            onClick={() => client.invalidateQueries()}
          >
            <RefreshCw size={16} />
          </button>
          <span>Local operator</span>
        </header>
        <main>
          <div className="wf-flex">
            <div>
              <h1>{page === 0 ? "Welcome to Workflo" : pages[page]}</h1>
              <p>
                Manifest verification · Committed JSON and TOML only · Local development
              </p>
            </div>
            {page === 0 &&
              action(!p ? 1 : 2, !p ? "Create project" : "Verify manifests")}
          </div>
          {(error || state.error || detail.error) && (
            <div role="alert">
              {error || String(state.error || detail.error)}{" "}
              {state.isError && "· Displayed data may be stale."}
            </div>
          )}
          {!data && !state.error && <p>Loading workspace…</p>}
          {data && page === 0 && (
            <>
              <div className="wf-stats">
                {[
                  [
                    "Active projects",
                    data.projects.filter(x => !x.archived).length,
                  ],
                  ["Active runs", (counts.Running || 0) + (counts.Queued || 0)],
                  ["Completed runs", counts.Completed || 0],
                  ["Trust level", "Local only"],
                ].map(([label, value], i) => {
                  const Icon = icons[i + 1];
                  return (
                    <button key={label} onClick={() => go([1, 3, 3, 4][i])}>
                      <Icon size={20} />
                      {label}
                      <strong>{value}</strong>
                    </button>
                  );
                })}
              </div>
              <div className="wf-grid">
                <Card title="Recent runs">
                  {list(runs.slice(0, 5))}
                  <button onClick={() => go(3)}>
                    View all runs <ArrowRight size={16} />
                  </button>
                </Card>
                <Card title="Manifest outcomes">
                  <p>Latest {runs.length} runs</p>
                  {["Passed", "Failed", "Inconclusive"].map(q => (
                    <div className="wf-flex" key={q}>
                      <Tag value={q} />
                      <b>{runs.filter(r => r.qa === q).length}</b>
                    </div>
                  ))}
                  <hr />
                  Local manifest checker · {data.os}
                  <p>Strict runners unavailable</p>
                </Card>
              </div>
              <Card title="Recent activity">
                {runs.slice(0, 3).map(r => (
                  <p key={r.id}>
                    {date(r.events.at(-1)!.at)} · {r.name} · {r.state}
                  </p>
                ))}
                {!runs.length && (
                  <p>Create a project and save a policy to begin.</p>
                )}
                <div className="wf-flex">
                  {[1, 2, 4].map(i => (
                    <button key={i} onClick={() => go(i)}>
                      {pages[i]} <ArrowRight size={15} />
                    </button>
                  ))}
                </div>
              </Card>
            </>
          )}
          {data && page === 1 && (
            <>
              <Card title="Create project">
                <form
                  onSubmit={e => {
                    e.preventDefault();
                    const form = new FormData(e.currentTarget);
                    submit("projects", Object.fromEntries(form), 1);
                    e.currentTarget.reset();
                  }}
                >
                  <label>
                    Project name
                    <input
                      required
                      maxLength={80}
                      name="name"
                      placeholder="Project name"
                    />
                  </label>
                  <label>
                    Authorized checkout
                    <select name="repository">
                      {data.repositories.map(r => (
                        <option key={r.id} value={r.id}>
                          {r.name} · {r.id.slice(0, 8)} ·{" "}
                          {r.head?.slice(0, 10) ?? "Unavailable"}
                        </option>
                      ))}
                    </select>
                  </label>
                  <button className="wf-primary" disabled={busy}>
                    <Plus size={16} />
                    Create project
                  </button>
                </form>
              </Card>
              {p && (
                <Card title="Project details">
                  {picker}
                  <p>
                    {source?.name ?? "Checkout unavailable"} ·{" "}
                    {p.policy ? "Policy v" + p.policy.version : "No policy"}
                  </p>
                  <code>{p.repository}</code>
                  <form
                    key={p.updated}
                    onSubmit={e => {
                      e.preventDefault();
                      submit(
                        "projects/" + p.id,
                        {
                          name: new FormData(e.currentTarget).get("name"),
                          repository: p.repository,
                          archived: p.archived,
                        },
                        1,
                        "PUT"
                      );
                    }}
                  >
                    <label>
                      Display name
                      <input
                        name="name"
                        defaultValue={p.name}
                        required
                        maxLength={80}
                      />
                    </label>
                    <button disabled={busy}>Save name</button>
                  </form>
                  <div className="wf-flex">
                    <button
                      disabled={busy}
                      onClick={() => {
                        if (
                          confirm(
                            p.archived
                              ? "Restore project?"
                              : "Archive project and keep its history?"
                          )
                        )
                          submit(
                            "projects/" + p.id,
                            {
                              name: p.name,
                              repository: p.repository,
                              archived: !p.archived,
                            },
                            1,
                            "PUT"
                          );
                      }}
                    >
                      {p.archived ? "Restore" : "Archive"}
                    </button>
                    {!p.archived && (
                      <button onClick={() => open(p, 2)}>
                        Configure manifest checks <ArrowRight size={16} />
                      </button>
                    )}
                  </div>
                  <h3>Recent project runs</h3>
                  {list(runs.filter(r => r.project === p.id))}
                </Card>
              )}
            </>
          )}
          {data &&
            page === 2 &&
            (!p ? (
              action(1, "Create project")
            ) : (
              <>
                <Card title="Manifest verification policy">
                  {picker}
                  {p.archived ? (
                    <p>Restore this project to verify changes.</p>
                  ) : (
                    <form
                      key={p.updated}
                      onSubmit={e => {
                        e.preventDefault();
                        const f = new FormData(e.currentTarget);
                        submit(
                          "policies",
                          {
                            project: p.id,
                            paths: String(f.get("paths"))
                              .split("\n")
                              .map(s => s.trim())
                              .filter(Boolean),
                            limit_kib: Number(f.get("size")),
                          },
                          2
                        );
                      }}
                    >
                      <label>
                        Committed JSON or TOML paths · one per line, up to 8
                        <textarea
                          required
                          rows={3}
                          name="paths"
                          defaultValue={
                            p.policy?.paths.join("\n") ?? "package.json"
                          }
                        />
                      </label>
                      <label>
                        Per-file limit (KiB)
                        <select
                          name="size"
                          defaultValue={p.policy?.limit_kib ?? 256}
                        >
                          {[64, 256, 1024].map(n => (
                            <option key={n}>{n}</option>
                          ))}
                        </select>
                      </label>
                      <button disabled={busy}>Save policy revision</button>
                    </form>
                  )}
                  <p>
                    Manifest v1 checks file presence, size, UTF-8 and syntax. No
                    build, test suite, security probe or VM runs.
                  </p>
                </Card>
                {p.policy && !p.archived && (
                  <Card title={"Run saved policy v" + p.policy.version}>
                    <code>{p.policy.id}</code>
                    <p>
                      {source?.name ?? "Checkout unavailable"} · {p.policy.paths.join(", ")} ·{" "}
                      {p.policy.limit_kib} KiB
                    </p>
                    <form
                      key={p.id + p.policy.id}
                      onSubmit={e => {
                        e.preventDefault();
                        const f = new FormData(e.currentTarget);
                        const body = {
                          project: p.id,
                          commit: f.get("commit"),
                          policy: p.policy?.id,
                          consent: f.has("consent"),
                        };
                        const serialized = JSON.stringify(body);
                        if (retry.current.body !== serialized)
                          retry.current = {
                            body: serialized,
                            key: crypto.randomUUID(),
                          };
                        submit("runs", { ...body, key: retry.current.key }, 3);
                      }}
                    >
                      <label>
                        Full commit SHA
                        <input
                          name="commit"
                          required
                          pattern="[a-f0-9]{40}"
                          defaultValue={source?.head ?? ""}
                        />
                      </label>
                      {data.model && (
                        <label>
                          <input type="checkbox" name="consent" /> Let local{" "}
                          {data.model} suggest check order using category names
                          only
                        </label>
                      )}
                      {!source?.head && <p role="alert">Checkout unavailable. Restore the configured Git checkout and refresh.</p>}
                      <button
                        className="wf-primary"
                        disabled={busy || !source?.head}
                      >
                        Verify manifests
                      </button>
                    </form>
                  </Card>
                )}
              </>
            ))}
          {data &&
            (page === 3 || page === 4) &&
            (!uid ? (
              <Card title={page === 3 ? "Run history" : "Evidence by run"}>
                <div className="wf-flex">
                  <input
                    aria-label="Search this page"
                    placeholder="Search this page by project, ID or SHA"
                    value={term}
                    onChange={e => search(e.target.value)}
                  />
                  <select
                    aria-label="Filter manifest results"
                    value={filter}
                    onChange={e => limit(e.target.value)}
                  >
                    <option value="">All manifest results</option>
                    {["Passed", "Failed", "Inconclusive"].map(v => (
                      <option key={v}>{v}</option>
                    ))}
                  </select>
                </div>
                {list(
                  runs.filter(
                    r =>
                      (!filter || r.qa === filter) &&
                      [r.name, r.commit, r.id]
                        .join(" ")
                        .toLowerCase()
                        .includes(term.toLowerCase())
                  )
                )}
                <div className="wf-flex">
                  <button disabled={!offset} onClick={() => move(offset - 25)}>
                    Previous
                  </button>
                  <button
                    disabled={!data.more}
                    onClick={() => move(offset + 25)}
                  >
                    Next
                  </button>
                </div>
              </Card>
            ) : current && detail.data ? (
              <Results detail={detail.data} back={() => go(page)} />
            ) : (
              !detail.error && <p>Loading run…</p>
            ))}
          {data && page === 5 && (
            <Card title="Local manifest checker">
              <p>
                {data.os} · Development only · One slot ·{" "}
                {counts.Running ? "In use" : "Idle"}
              </p>
              <p>
                No enrolled runner connection. Heartbeats, VM images and
                production capacity are unavailable.
              </p>
            </Card>
          )}
          {data && page === 6 && (
            <Card title="Local check planner">
              <p>
                {data.model
                  ? "llama.cpp · " + data.model + " · Optional per run"
                  : "Off · No model configured"}
              </p>
              <p>
                One suggestion, 32 output tokens, no tool permissions or hosted
                calls. The checker validates every selected file regardless of
                order.
              </p>
              <h3>Governed agent roles</h3>
              <p>
                One deterministic runtime, not a fleet of agents. Only the
                Admission Inspector is an implemented profile today; the
                production dashboard shows missions only inside Runs detail,
                with no standalone Agents screen.
              </p>
              <ul>
                <li>
                  <b>Mission Supervisor</b> — builds and sequences the admitted
                  mission (deterministic service). Implemented.
                </li>
                <li>
                  <b>Admission Inspector</b> — admission_consistency_v1,
                  read-only. Implemented profile admission-inspector@1.0.0.
                </li>
                <li>
                  <b>Source Ingestor</b> — exact-revision acquisition through
                  an approved adapter. Planned; no profile yet.
                </li>
                <li>
                  <b>Test Executor</b> — runs the fixed approved profile in
                  the development runner. Planned as a governed profile.
                </li>
                <li>
                  <b>QA Reconciler</b> — deterministic QA classification over
                  validated evidence. Planned; no profile yet.
                </li>
                <li>
                  <b>Evidence Collector</b> — hashes, binds and persists
                  outputs. Partial; host collection exists, no profile yet.
                </li>
              </ul>
              <h3>Recent decisions</h3>
              {runs.filter(r => r.activity?.calls).map(row)}
              {!runs.some(r => r.activity?.calls) && (
                <p>No recent planner requests.</p>
              )}
            </Card>
          )}
          {data && page === 7 && (
            <Card title="Local workspace">
              <p>Single operator · Local SQLite storage · /v2/preview</p>
              <p>
                Launch with approved Git checkout paths to change repository
                access. GitHub OAuth, strict runners and hosted providers are
                unavailable here.
              </p>
              <h3>Development public key</h3>
              <code>{data.signer}</code>
              <h3>Project updates</h3>
              {data.projects.map(x => (
                <p key={x.id}>
                  {x.name} · {date(x.updated)}
                </p>
              ))}
            </Card>
          )}
        </main>
      </div>
    </div>
  );
}

function Results({ detail, back }: { detail: Detail; back: () => void }) {
  const { payload: r, receipt, valid } = detail;
  return (
    <>
      <button onClick={back}>← Back to list</button>
      <Card title={r.name}>
        <code>{r.id}</code>
        {r.state === "Interrupted" && <p role="alert">Workflo stopped before verification finished. Submit a new run to retry.</p>}
        {r.state === "Failed" && <p role="alert">{r.error ?? "Verification failed. Check the checkout and retry."}</p>}
        {active(r) && <p role="status">Waiting for manifest results…</p>}
        {r.state === "Completed" && !valid && <p role="alert">Receipt missing or invalid. Do not rely on these results.</p>}
        <div className="wf-flex">
          {[
            ["Execution", r.state],
            ["Manifest checks", r.qa],
            ["Trust", r.trust],
          ].map(([label, v]) => (
            <div key={label}>
              <h3>{label}</h3>
              <Tag value={v} />
            </div>
          ))}
        </div>
        <h3>
          {r.repoName} · Python {r.runtime} · Manifest v1
        </h3>
        <code>{r.commit}</code>
        <p>
          Policy v{r.snapshot.version} · {r.snapshot.limit_kib} KiB ·{" "}
          {r.snapshot.paths.join(", ")}
        </p>
        <code>{r.snapshot.id}</code>
      </Card>
      <Card title="Attempt timeline">
        <code>{r.attempt}</code>
        {r.events.map(e => (
          <p key={e.stage}>
            {date(e.at)} · {e.stage}
          </p>
        ))}
        <p>
          Elapsed{" "}
          {(
            (Date.parse(r.events.at(-1)!.at) - Date.parse(r.events[0].at)) /
            1000
          ).toFixed(3)}{" "}
          s between recorded events
        </p>
        {r.activity && (
          <p>
            Planner · {r.activity.status} {r.activity.model} ·{" "}
            {r.activity.calls} calls{" "}
            {r.activity.first && "· First category " + r.activity.first}
          </p>
        )}
      </Card>
      <Card title="Evidence and findings">
        {r.artifacts?.map(a => (
          <div key={a.path}>
            <hr />
            <b>{a.path}</b> · {a.bytes ?? "—"} bytes · <Tag value={a.result} />
            <code>{a.sha256}</code>
          </div>
        )) ?? <p>{active(r) ? "Evidence pending." : "No manifest available."}</p>}
      </Card>
      <Card title="Development receipt">
        {receipt ? (
          <>
            <Tag value={valid ? "Local signature valid" : "Invalid"} />
            <p>{receipt.version} · Ed25519 · Local signer</p>
            <code>{receipt.signer}</code>
            <p>Signature</p>
            <code>{receipt.signature}</code>
            <a
              download={"workflo-" + r.id + ".json"}
              href={
                "data:application/json;charset=utf-8," +
                encodeURIComponent(JSON.stringify(detail, null, 2))
              }
            >
              <Download size={16} /> Export evidence and receipt
            </a>
          </>
        ) : (
          <p>{active(r) ? "Receipt pending." : "No receipt issued."}</p>
        )}
        <p>
          Local observations only. No VM teardown, independent signer or
          production trust verified.
        </p>
      </Card>
    </>
  );
}
