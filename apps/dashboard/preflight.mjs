import { createDecipheriv } from "node:crypto";
import postgres from "postgres";

function requireSafe(condition) {
  if (!condition) throw Error("Dashboard preflight failed");
}

export function configuration(env) {
  const origins = [
    env.WORKFLO_DASHBOARD_ORIGIN,
    env.WORKFLO_CONTROL_ORIGIN,
  ].map(value => {
    const url = new URL(value);
    requireSafe(
      url.origin === value &&
        (url.protocol === "https:" ||
          (env.WORKFLO_LOCAL_TEST === "1" &&
            url.hostname === "127.0.0.1" &&
            url.protocol === "http:"))
    );
    return url;
  });
  if (env.WORKFLO_LOCAL_TEST === "1") {
    requireSafe(
      origins.every(o => o.hostname === "127.0.0.1") &&
        (!env.WORKFLO_BIND || env.WORKFLO_BIND === "127.0.0.1") &&
        !["prod", "production"].includes(
          env.ENVIRONMENT?.trim().toLowerCase()
        ) &&
        !/^(true|yes|1|on)$/i.test(env.PRODUCTION?.trim())
    );
  }
  const { LOGIN_PROXY_KEY_HEX: proxy, WORKFLO_SESSION_KEY_HEX: key } = env;
  requireSafe(
    proxy !== key &&
      [key, proxy].every(
        k => /^[a-f0-9]{64}$/.test(k ?? "") && new Set(k).size > 1
      )
  );
  const db = new URL(env.WORKFLO_SESSION_DATABASE);
  requireSafe(
    ["postgresql:", "postgres:"].includes(db.protocol) &&
      db.username === "wf_dashboard" &&
      db.hostname &&
      !db.search &&
      !db.hash &&
      /^\/[a-zA-Z0-9_-]+$/.test(db.pathname)
  );
  return { origin: origins[0], db, key };
}

export async function preflight(env = process.env) {
  try {
    const { origin, db, key } = configuration(env);
    const sql = postgres(env.WORKFLO_SESSION_DATABASE, {
      max: 1,
      connect_timeout: 3,
      ssl: db.hostname === "127.0.0.1" ? false : { rejectUnauthorized: true },
      connection: { statement_timeout: 4000 },
    });
    try {
      const [row] = await sql`
 SELECT current_user='wf_dashboard'
 AND NOT (rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication)
 AND NOT EXISTS(SELECT FROM pg_auth_members m WHERE m.member=r.oid)
 AND NOT pg_has_role(current_user, c.relowner, 'MEMBER')
 AND NOT pg_has_role(current_user, d.datdba, 'MEMBER')
 AND NOT has_schema_privilege('dashboard','CREATE')
 AND has_table_privilege(c.oid,'SELECT') AND has_table_privilege(c.oid,'INSERT')
 AND has_table_privilege(c.oid,'DELETE') AND NOT has_table_privilege(c.oid,'UPDATE,TRUNCATE')
 AND NOT EXISTS (SELECT FROM pg_class t JOIN pg_namespace n ON n.oid=t.relnamespace
 WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND n.nspname NOT LIKE 'pg_toast%'
 AND t.relkind IN ('r','p') AND t.oid<>c.oid)
 AS ok FROM pg_roles r, pg_class c, pg_database d WHERE r.rolname=current_user
 AND c.oid='dashboard.sessions'::regclass AND d.datname=current_database()`;
      requireSafe(row?.ok);
      // Authenticate all live envelopes. A wrong key must never silently discard sessions.
      const rows =
        await sql`SELECT slot,handle_hash,sealed FROM dashboard.sessions WHERE expires_at>clock_timestamp() LIMIT 501`;
      requireSafe(rows.length <= 500);
      for (const { slot, handle_hash, sealed } of rows) {
        requireSafe(slot >= 1 && slot <= 500);
        const decipher = createDecipheriv(
          "aes-256-gcm",
          Buffer.from(key, "hex"),
          sealed.subarray(0, 12)
        );
        decipher.setAAD(Buffer.from(handle_hash));
        decipher.setAuthTag(sealed.subarray(12, 28));
        decipher.update(sealed.subarray(28));
        decipher.final();
      }
      return origin;
    } finally {
      await sql.end({ timeout: 2 });
    }
  } catch {
    throw Error(
      "Dashboard preflight failed. Check origins, keys, database privileges and live session integrity."
    );
  }
}
