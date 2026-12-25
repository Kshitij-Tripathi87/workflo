import { randomBytes } from "node:crypto";
import { NextRequest, NextResponse } from "next/server";

import {
  readSession,
  removeSession,
  saveSession,
  loginHeaders,
} from "@/lib/serverSessions";
const id = "[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}";
const org = "/v1/workspaces/" + id;
const project = org + "/projects/" + id;
const query = "\\?org=" + id;
const scope = query + "&project=" + id;
const policy = "/v2/projects/" + id + "/policy" + query;
const allowed: Record<string, RegExp> = Object.fromEntries(
  Object.entries({
    GET: [
      "/v1/workspaces",
      "/v1/workspaces/invitations",
      org + "/(?:projects|members|invitations|audit)",
      project + "/members",
      policy,
      "/v2/runs" + scope + "&limit=20&offset=[0-9]{1,10}",
      "/v2/runs/" + id + scope,
      "/v2/runs/" + id + "/agent-graphs" + scope,
      "/v2/runs/" + id + "/missions" + scope,
      "/v2/missions/" + id + scope,
      "/v2/missions/" + id + "/activity" +
        scope + "&after_seq=[0-9]{1,10}&limit=[0-9]{1,3}",
      "/v2/agent/registry" + query,
    ],
    POST: [
      "/v1/workspaces/invitations/" + id + "/accept",
      org + "/(?:projects|invitations)",
      "/v2/runs" + query,
      "/v2/runs/" + id + "/cancel" + scope,
      "/v2/runs/" + id + "/agent-graphs" + scope,
      "/v2/runs/" + id + "/missions" + scope + "(?:&review=true)?",
    ],
    DELETE: [
      org + "/(?:members|invitations)/" + id,
      project + "/members/" + id,
    ],
    PUT: [project + "/members/" + id, policy],
  }).map(([method, paths]) => [
    method,
    new RegExp("^(?:" + paths.join("|") + ")$"),
  ])
);

function reply(status: number, data: unknown = null) {
  return NextResponse.json(data, {
    status,
    headers: {
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
    },
  });
}
function endpoint(value: string) {
  const url = new URL(value);
  if (
    url.origin !== value ||
    (url.protocol !== "https:" &&
      !(url.protocol === "http:" && url.hostname === "127.0.0.1"))
  )
    throw Error("Invalid server origin");
  return url;
}
export async function POST(req: NextRequest) {
  const origin = process.env.WORKFLO_DASHBOARD_ORIGIN;
  const upstream = process.env.WORKFLO_CONTROL_ORIGIN;
  if (!origin || !upstream) return reply(503);
  if (
    req.headers.get("origin") !== origin ||
    req.headers.get("x-workflo") !== "workspace" ||
    req.headers.get("content-type") !== "application/json"
  )
    return reply(403);
  const size = Number(req.headers.get("content-length"));
  if (
    !Number.isInteger(size) ||
    size < 2 ||
    size > 16384 ||
    req.headers.has("transfer-encoding")
  )
    return reply(413);
  const payload = await req.json().catch(() => null);
  if (!payload || typeof payload.path !== "string") return reply(400);
  const { path, method, body, key } = payload;
  try {
    const secure = endpoint(origin).protocol === "https:";
    const name = secure ? "__Host-workflo" : "workflo-local";
    const cookie = {
      httpOnly: true,
      sameSite: "strict" as const,
      secure,
      path: "/",
    };
    const sid = req.cookies.get(name)?.value ?? "";

    const api = endpoint(upstream);
    const send = (route: string, options: RequestInit) => {
      return fetch(new URL(route, api), {
        ...options,
        redirect: "error",
        cache: "no-store",
        signal: AbortSignal.timeout(12000),
      });
    };
    const clear = (status: number) => {
      const response = reply(status);
      response.cookies.set(name, "", { ...cookie, maxAge: 0 });
      return response;
    };
    const revoke = async (token: string) => {
      const res = await send("/v1/auth/token/revoke", {
        method: "POST",
        body: new URLSearchParams({
          token,
          client_id: "workflo_cli",
          token_type_hint: "access_token",
        }),
      });
      return res.ok && (await res.json()).revoked === true;
    };
    let session;
    try {
      session = await readSession(sid);
    } catch {
      if (path === "logout") {
        try {
          await removeSession(sid);
        } catch {
          /* Report uncertain revocation below. */
        }
        return clear(502);
      }
      return reply(503);
    }
    if (path === "login" && session) return reply(409);
    // Bind even delayed requests to the browser account that rendered the UI.
    const context = req.headers.get("x-workflo-context");
    if (
      session &&
      (context || method !== "GET" || path !== "/v1/workspaces") &&
      context !== session.context
    )
      return reply(context ? 401 : 403);
    if (path === "logout") {
      if (!session) return clear(200);
      let removed = false;
      try {
        await removeSession(sid);
        removed = true;
      } catch {
        /* Still revoke upstream. */
      }
      try {
        return clear((await revoke(session.token)) && removed ? 200 : 502);
      } catch {
        return clear(502);
      }
    }
    if (path === "login") {
      if (typeof body?.email !== "string" || typeof body?.password !== "string")
        return reply(400);

      const res = await send("/v1/auth/login", {
        headers: loginHeaders(body.email, body.password),
        method: "POST",
        body: new URLSearchParams({
          email: body.email,
          password: body.password,
        }),
      });
      if (!res.ok) return reply(res.status);
      const pair = await res.json();
      if (
        typeof pair.access_token !== "string" ||
        !Number.isSafeInteger(pair.expires_in) ||
        pair.expires_in < 1
      )
        return reply(502);
      const handle = randomBytes(32).toString("hex");
      const age = Math.min(pair.expires_in, 900);
      let saved = false;
      try {
        saved = await saveSession(handle, {
          context: randomBytes(16).toString("hex"),
          token: pair.access_token,
          expires: Date.now() + age * 1000,
        });
      } finally {
        if (!saved) await revoke(pair.access_token);
      }
      if (!saved) return reply(503);
      const response = reply(200, { expiresIn: age });
      response.cookies.set(name, handle, { ...cookie, maxAge: age });
      return response;
    }
    if (!session) return reply(401);
    if (
      typeof method !== "string" ||
      !Object.hasOwn(allowed, method) ||
      !allowed[method].test(path) ||
      /[\r\n]/.test(path)
    )
      return reply(403);
    const headers = new Headers({ authorization: "Bearer " + session.token });
    if (body !== undefined) headers.set("content-type", "application/json");
    const missionPost =
      path.startsWith("/v2/runs/") && (path.includes("/missions?") || path.includes("/agent-graphs?"));
    if (method === "POST" && (path.startsWith("/v2/runs?") || missionPost)) {
      if (typeof key !== "string" || !new RegExp("^" + id + "$").test(key))
        return reply(400);
      headers.set("Idempotency-Key", key);
    }
    const res = await send(path, {
      method,
      headers,
      body: method === "GET" ? undefined : JSON.stringify(body),
    });
    if (res.status === 401) {
      await removeSession(sid);
      return reply(401);
    }
    if (!res.ok) return reply(res.status);
    const data = res.status === 204 ? null : await res.json();
    if (!(await readSession(sid)) || session.expires <= Date.now())
      return reply(401);
    const response = reply(200, data);
    response.headers.set("X-Workflo-Context", session.context);
    response.headers.set("X-Session-Until", String(session.expires));
    return response;
  } catch {
    return reply(502);
  }
}
