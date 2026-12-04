import { startPostgres } from "../../../tests/verification/ci-09/postgres";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const PG_PORT = 55632;
export const MIGRATIONS_DIR = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "..",
  "migrations"
);

export default async function setup() {
  const postgres = await startPostgres({
    port: PG_PORT,
    database: "workflo_test",
    prefix: "workflo-pg-",
  });
  try {
    const { Db } = await import("../src/client");
    const { migrate } = await import("../src/migrate");
    const db = Db.fromUrl(
      `postgres://postgres:postgres@127.0.0.1:${PG_PORT}/workflo_test`
    );
    try {
      await migrate(db, MIGRATIONS_DIR);
    } finally {
      await db.close();
    }
    return () => postgres.stop();
  } catch (error) {
    try {
      await postgres.stop();
    } catch (cleanupError) {
      throw new AggregateError(
        [error, cleanupError],
        "Database setup and cleanup failed"
      );
    }
    throw error;
  }
}
