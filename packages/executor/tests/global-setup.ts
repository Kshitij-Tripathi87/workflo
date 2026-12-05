import { startPostgres } from "../../../tests/verification/ci-09/postgres";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const PG_PORT = 55634;

const migrationsDir = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "..",
  "..",
  "db",
  "migrations"
);

export default async function setup() {
  const postgres = await startPostgres({
    port: PG_PORT,
    database: "workflo_executor_test",
    prefix: "workflo-exec-pg-",
  });
  try {
    const { Db, migrate } = await import("@workflo/db");
    const db = Db.fromUrl(
      `postgres://postgres:postgres@127.0.0.1:${PG_PORT}/workflo_executor_test`
    );
    try {
      await migrate(db, migrationsDir);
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
