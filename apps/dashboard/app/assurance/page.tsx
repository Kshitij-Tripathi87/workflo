"use client";

import { FormEvent, useState } from "react";
import { apiFetch } from "../../lib/api";

type ActionView = {
  action_id: string;
  project_id: string;
  phase: string;
  request: { agent_id: string; contract_id: string; contract_version: number; image_digest: string };
  execution: { status: string } | null;
  observation: { observation: { image: string; rollout_ready: boolean } } | null;
  decision: { result: string; reason: string; qa: string } | null;
  receipt: { status: string };
  observer: { state: string; last_seen_at: string | null };
  image_qa: { producer_id: string; image_digest: string; suite_digest: string; report_digest: string } | null;
  events: { sequence: number; kind: string; at: string }[];
};

export default function AssurancePage() {
  const [actionId, setActionId] = useState("");
  const [token, setToken] = useState("");
  const [action, setAction] = useState<ActionView>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function load(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setAction(undefined);
    try {
      const value = await apiFetch<ActionView>(`/v2/assurance/actions/${encodeURIComponent(actionId.trim())}`, {
        cache: "no-store",
        redirect: "error",
        headers: { Authorization: `Bearer ${token.trim()}` },
      });
      setAction(value);
      if (value.decision?.result === "consistent") {
        try {
          await apiFetch<unknown>(`/v2/assurance/actions/${encodeURIComponent(value.action_id)}/receipt`, {
            cache: "no-store",
            redirect: "error",
            headers: { Authorization: `Bearer ${token.trim()}` },
          });
          setAction({ ...value, receipt: { status: "Verified by Workflo" } });
        } catch {
          setAction({ ...value, receipt: { status: "Unavailable to this session" } });
        }
      }
    } catch {
      setError("The action is unavailable. Check the action ID, project access, and token expiry.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto max-w-4xl space-y-6 px-5 py-10">
      <h1 className="text-3xl font-semibold">Deployment assurance</h1>
      <form onSubmit={load} className="grid gap-4 rounded-lg border p-4 sm:grid-cols-2">
        <label className="grid gap-1">
          Action ID
          <input required value={actionId} onChange={(event) => setActionId(event.target.value)}
            className="rounded border p-2" pattern="act_[a-f0-9]{32}" />
        </label>
        <label className="grid gap-1">
          Workflo access token
          <input required type="password" autoComplete="off" value={token}
            onChange={(event) => setToken(event.target.value)} className="rounded border p-2" />
        </label>
        <button disabled={busy} className="w-fit rounded bg-slate-900 px-4 py-2 text-white disabled:opacity-50">
          {busy ? "Loading…" : "Load or refresh action"}
        </button>
      </form>
      {error && <p role="alert" className="text-red-700">{error}</p>}
      {action && (
        <>
          <h2 className="break-all text-xl font-semibold">{action.action_id}</h2>
          <dl className="grid gap-3 rounded-lg border p-4 sm:grid-cols-2">
            {[
              ["Project", action.project_id],
              ["Agent", action.request.agent_id],
              ["Contract", `${action.request.contract_id} v${action.request.contract_version}`],
              ["Lifecycle", action.phase],
              ["Requested image digest", action.request.image_digest],
              ["Execution", action.execution?.status ?? "Pending"],
              ["Observer", action.observer.state],
              ["Last observer heartbeat", action.observer.last_seen_at ?? "Unknown"],
              ["Observed image", action.observation?.observation.image ?? "Awaiting observation"],
              ["Rollout", action.observation ? (action.observation.observation.rollout_ready ? "Ready" : "Unconfirmed") : "Unknown"],
              ["Decision", action.decision?.result ?? "Pending"],
              ["Decision reason", action.decision?.reason ?? "Pending"],
              ["QA", action.decision?.qa ?? "Pending"],
              ["QA image digest", action.image_qa?.image_digest ?? "Awaiting evidence"],
              ["QA report digest", action.image_qa?.report_digest ?? "Awaiting evidence"],
              ["Receipt", action.receipt.status],
            ].map(([label, value]) => (
              <div key={label} className="min-w-0"><dt className="font-medium">{label}</dt><dd className="break-all">{value}</dd></div>
            ))}
          </dl>
          <h2 className="text-xl font-semibold">Action history</h2>
          <ol className="divide-y rounded-lg border">
            {action.events.map((event) => (
              <li className="flex flex-wrap justify-between gap-2 p-3" key={event.sequence}>
                <span>{event.kind}</span><time dateTime={event.at}>{event.at}</time>
              </li>
            ))}
          </ol>
        </>
      )}
    </main>
  );
}
