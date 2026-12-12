import {
  createCipheriv,
  createDecipheriv,
  createHash,
  randomBytes,
} from "node:crypto";
import postgres from "postgres";
import type { AsyncLocalStorage } from "node:async_hooks";
import { createHmac } from "node:crypto";

type Session = { context: string; token: string; expires: number };
const local = new Map<string, Session>();
let pool: ReturnType<typeof postgres> | undefined;

function hash(handle: string) {
  return createHash("sha256").update(handle).digest("hex");
}
function store() {
  const url = process.env.WORKFLO_SESSION_DATABASE;
  const key = process.env.WORKFLO_SESSION_KEY_HEX;
  const proxy = process.env.LOGIN_PROXY_KEY_HEX;
  if (
    !url &&
    !key &&
    !proxy &&
    process.env.WORKFLO_DASHBOARD_ORIGIN?.startsWith("http://127.0.0.1:")
  )
    return null;
  if (
    !url ||
    !key ||
    !proxy ||
    key === proxy ||
    ![key, proxy].every(k => /^[0-9a-f]{64}$/.test(k))
  )
    throw Error("Incomplete dashboard configuration");
  const parsed = new URL(url);
  if (parsed.search || !["postgres:", "postgresql:"].includes(parsed.protocol))
    throw Error("Invalid session database");
  const loopback = parsed.hostname === "127.0.0.1";
  pool ??= postgres(url, {
    max: 5,
    connect_timeout: 3,
    idle_timeout: 20,
    ssl: loopback ? false : { rejectUnauthorized: true },
    connection: { statement_timeout: 4000 },
  });
  return { sql: pool, key: Buffer.from(key, "hex") };
}
export async function readSession(
  handle: string
): Promise<Session | undefined> {
  const db = store();
  if (!/^[0-9a-f]{64}$/.test(handle)) return;
  const id = hash(handle);
  if (!db) {
    const entry = local.get(id);
    if (entry && entry.expires > Date.now()) return entry;
    local.delete(id);
    return;
  }
  const [row] =
    await db.sql`SELECT sealed FROM dashboard.sessions WHERE handle_hash=${id} AND expires_at>clock_timestamp()`;
  if (!row) return;
  const sealed: Buffer = row.sealed;
  const cipher = createDecipheriv(
    "aes-256-gcm",
    db.key,
    sealed.subarray(0, 12)
  );
  cipher.setAAD(Buffer.from(id));
  cipher.setAuthTag(sealed.subarray(12, 28));
  const session: Session = JSON.parse(
    Buffer.concat([
      cipher.update(sealed.subarray(28)),
      cipher.final(),
    ]).toString()
  );
  if (session.expires > Date.now()) return session;
}
export async function removeSession(handle: string) {
  const db = store();
  if (!db) {
    local.delete(hash(handle));
    return;
  }
  await db.sql`DELETE FROM dashboard.sessions WHERE handle_hash=${hash(handle)}`;
}
export async function saveSession(handle: string, session: Session) {
  const db = store(),
    id = hash(handle);
  if (!db) {
    local.forEach((s, k) => {
      if (s.expires <= Date.now()) local.delete(k);
    });
    if (local.size >= 500) return false;
    local.set(id, session);
    return true;
  }
  const iv = randomBytes(12),
    cipher = createCipheriv("aes-256-gcm", db.key, iv);
  cipher.setAAD(Buffer.from(id));
  const data = Buffer.concat([
    cipher.update(JSON.stringify(session)),
    cipher.final(),
  ]);
  const sealed = Buffer.concat([iv, cipher.getAuthTag(), data]);
  return db.sql.begin(async tx => {
    await tx`SELECT pg_advisory_xact_lock(11803, 500)`;
    await tx`DELETE FROM dashboard.sessions WHERE expires_at<=clock_timestamp()`;
    const result =
      await tx`INSERT INTO dashboard.sessions(slot,handle_hash,sealed,expires_at)
 SELECT n,${id},${sealed},${new Date(session.expires)} FROM generate_series(1,500) AS n
 WHERE NOT EXISTS (SELECT FROM dashboard.sessions WHERE slot=n) LIMIT 1 RETURNING slot`;
    return result.length === 1;
  });
}
export function loginHeaders(email: string, password: string) {
  const headers = new Headers();
  const key = process.env.LOGIN_PROXY_KEY_HEX;
  if (!key) return headers;
  const socket = (
    globalThis as typeof globalThis & { [k: symbol]: AsyncLocalStorage<string> }
  )[Symbol.for("workflo.socket")];
  const address = socket?.getStore();
  if (!address) throw Error("Missing socket attribution");
  const stamp = String(Math.floor(Date.now() / 1000));
  const mac = createHmac("sha256", Buffer.from(key, "hex"))
    .update(
      JSON.stringify(["POST /v1/auth/login", stamp, address, email, password])
    )
    .digest("hex");
  headers.set("X-Workflo-Login", [stamp, address, mac].join("|"));
  return headers;
}
