"""Apply the scoped CI-09 setup migration after recording red evidence."""
from pathlib import Path

root = Path(__file__).resolve().parents[4]
for package, database, prefix in [
    ('db','workflo_test','workflo-pg-'),
    ('events','workflo_events_test','workflo-events-pg-'),
    ('executor','workflo_executor_test','workflo-exec-pg-'),
]:
    target = root/'packages'/package/'tests/global-setup.ts'
    source = target.read_text()
    assert 'new EmbeddedPostgres' in source, 'Refusing to rewrite a changed setup'
    source = source.replace('import EmbeddedPostgres from "embedded-postgres";',
        'import { startPostgres } from "../../../tests/verification/ci-09/postgres";')
    source = source.replace('import { mkdtemp, rm } from "node:fs/promises";\n','')
    source = source.replace('import { tmpdir } from "node:os";\n','')
    source = source[:source.index('export default async function setup()')]
    imports = ('const { Db } = await import("../src/client");\n    const { migrate } = await import("../src/migrate");' if package=='db'
        else 'const { Db, migrate } = await import("@workflo/db");')
    migrations = 'MIGRATIONS_DIR' if package=='db' else 'migrationsDir'
    body = '''export default async function setup() {
  const postgres = await startPostgres({
    port: PG_PORT,
    database: "DATABASE",
    prefix: "PREFIX",
  });
  try {
    IMPORTS
    const db = Db.fromUrl(`postgres://postgres:postgres@127.0.0.1:${PG_PORT}/DATABASE`);
    try {
      await migrate(db, MIGRATIONS);
    } finally {
      await db.close();
    }
    return () => postgres.stop();
  } catch (error) {
    try {
      await postgres.stop();
    } catch (cleanupError) {
      throw new AggregateError([error, cleanupError], "Database setup and cleanup failed");
    }
    throw error;
  }
}
'''.replace('DATABASE',database).replace('PREFIX',prefix).replace('IMPORTS',imports).replace('MIGRATIONS',migrations)
    target.write_text(source+body)
    print(target.relative_to(root))
