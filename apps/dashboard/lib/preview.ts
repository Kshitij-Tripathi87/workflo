export type Policy = {
  id: string;
  version: number;
  paths: string[];
  limit_kib: number;
};
export type Project = {
  id: string;
  name: string;
  repository: string;
  archived: boolean;
  updated: string;
  policy?: Policy;
};
export type Run = {
  id: string;
  attempt: string;
  project: string;
  name: string;
  repoName: string;
  repository: string;
  commit: string;
  snapshot: Policy;
  state: string;
  qa: string;
  error?: string;
  trust: string;
  runtime: string;
  events: { stage: string; at: string }[];
  activity?: { status: string; model?: string; calls: number; first?: string };
  artifacts?: {
    path: string;
    bytes?: number;
    sha256?: string;
    result: string;
  }[];
};
export type Detail = {
  payload: Run;
  receipt?: { signature: string; signer: string; version: string };
  valid: boolean;
};
export type State = {
  projects: Project[];
  repositories: { id: string; name: string; head: string | null }[];
  model: string | null;
  os: string;
  signer: string;
  counts: Record<string, number>;
  runs: Run[];
  more: boolean;
};
export async function api<T>(
  path: string,
  body?: unknown,
  method = body ? "POST" : "GET"
): Promise<T> {
  const response = await fetch("/v2/preview/" + path, {
    method,
    signal: AbortSignal.timeout(15000),
    headers: {
      Authorization: "Bearer " + sessionStorage.getItem("wf-session"),
      "Content-Type": "application/json",
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok)
    throw new Error(
      ((await response.json().catch(() => null))?.detail ||
        "Service unavailable") +
        " · " +
        (response.headers.get("x-request-id") || response.status)
    );
  return response.json();
}
