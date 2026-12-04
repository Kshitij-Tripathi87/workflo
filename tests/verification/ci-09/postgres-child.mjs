import { createRequire } from "node:module";
import { mkdtemp, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";

// Resolve the dependency of the package whose global setup started us, rather
// than introducing a new root dependency or borrowing another worktree's code.
const require = createRequire(path.resolve("package.json"));
const { default: EmbeddedPostgres } = await import(
  require.resolve("embedded-postgres")
);
const [port, database, prefix] = process.argv.slice(2);
const directory = await mkdtemp(path.join(tmpdir(), prefix));
const embedded = new EmbeddedPostgres({
  databaseDir: directory,
  port: Number(port),
  user: "postgres",
  password: "postgres",
  persistent: false,
  initdbFlags: ["--encoding=UTF-8", "--locale=C"],
  onLog: () => undefined,
  onError: error => process.stderr.write(String(error) + "\n"),
});

let cleanup;
function stop() {
  return (cleanup ??= (async () => {
    // A failed server start can leave the pinned library's process reference
    // pointing at an already exited child; its stop() would wait forever.
    const server = embedded.process;
    if (server && (server.exitCode !== null || server.signalCode !== null)) {
      embedded.process = undefined;
    }
    await embedded.stop();
    await rm(directory, { recursive: true, force: true });
  })());
}
function report(error) {
  if (process.connected)
    process.send({ type: "error", message: String(error) });
  process.exitCode = 1;
}
async function shutdown() {
  try {
    await startup.catch(() => undefined);
    await stop();
  } catch (error) {
    report(error);
  } finally {
    if (process.connected) process.disconnect();
  }
}
process.on("message", message => {
  if (message?.type === "stop") void shutdown();
});
process.once("disconnect", () => {
  void shutdown();
});
const startup = (async () => {
  await embedded.initialise();
  await embedded.start();
  const client = embedded.getPgClient();
  try {
    await client.connect();
    await client.query(`CREATE DATABASE ${client.escapeIdentifier(database)}`);
  } finally {
    await client.end();
  }
  const pid = Number(
    (await readFile(path.join(directory, "postmaster.pid"), "utf8")).split(
      "\n"
    )[0]
  );
  if (process.connected) process.send({ type: "ready", pid, directory });
})();
startup.catch(async error => {
  report(error ?? new Error("PostgreSQL failed to start"));
  try {
    await stop();
  } catch (cleanupError) {
    report(cleanupError);
  }
  if (process.connected) process.disconnect();
});
