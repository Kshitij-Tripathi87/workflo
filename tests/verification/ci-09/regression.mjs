import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import {
  existsSync,
  readFileSync,
  readdirSync,
  unlinkSync,
  writeFileSync,
} from "node:fs";
import net from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "../../.."
);
const pnpm = process.env.CI09_PNPM ?? "pnpm";
assert.equal(
  process.platform,
  "linux",
  "Lifecycle regression requires Linux process observation"
);
assert(
  existsSync("/proc"),
  "Linux process observation is required, not optional"
);
const env = {
  ...process.env,
  CI: "true",
  TURBO_FORCE: "true",
  TURBO_TELEMETRY_DISABLED: "1",
};
const prefixes = [
  "workflo-pg-",
  "workflo-events-pg-",
  "workflo-exec-pg-",
  "workflo-ci09-",
];
function directories() {
  return readdirSync(tmpdir())
    .filter(name => prefixes.some(prefix => name.startsWith(prefix)))
    .sort();
}
function servers() {
  if (!existsSync("/proc")) return [];
  const result = [];
  for (const entry of readdirSync("/proc").filter(name => /^\d+$/.test(name))) {
    try {
      const args = readFileSync(`/proc/${entry}/cmdline`, "utf8");
      if (
        args.includes("postgres") &&
        prefixes.some(prefix => args.includes(prefix))
      )
        result.push(entry);
    } catch {
      /* Processes can exit during observation. */
    }
  }
  return result.sort();
}
async function portClosed(port) {
  await new Promise((resolve, reject) => {
    const socket = net.connect({ host: "127.0.0.1", port });
    socket.setTimeout(2000);
    socket.on("connect", () => {
      socket.destroy();
      reject(new Error(`Leaked PostgreSQL port ${port}`));
    });
    socket.on("error", error => {
      socket.destroy();
      if (error.code === "ECONNREFUSED") resolve();
      else reject(error);
    });
    socket.on("timeout", () => {
      socket.destroy();
      reject(new Error(`Cannot verify port ${port}`));
    });
  });
}
const fixtures = [];
function fixture(filename, content) {
  assert(!existsSync(filename), `Refusing to overwrite ${filename}`);
  fixtures.push(filename);
  writeFileSync(filename, content);
}
async function invoke(label, args, cwd, expected, port) {
  const beforeDirs = directories();
  const beforeServers = servers();
  const result = spawnSync(pnpm, args, {
    cwd,
    env,
    encoding: "utf8",
    timeout: 240_000,
    maxBuffer: 8 * 1024 * 1024,
  });
  process.stdout.write(
    `\n${label}: ${JSON.stringify(args)}; cwd=${path.relative(root, cwd) || "."}; exit=${result.status}\n`
  );
  process.stdout.write(result.stdout ?? "");
  process.stderr.write(result.stderr ?? "");
  assert(!result.error, String(result.error));
  assert.equal(result.signal, null, "Process must exit normally");
  assert.equal(result.status, expected, `${label} exit status`);
  const text = ((result.stdout ?? "") + (result.stderr ?? "")).replace(
    /\x1b\[[0-?]*[ -/]*[@-~]/g,
    ""
  );
  if (label.endsWith("deliberate failure"))
    assert.match(text, /Tests\s+1 failed/);
  if (label.endsWith("success")) assert.match(text, /Tests\s+1 passed/);
  if (label.endsWith("setup failure"))
    assert.match(text, /CI09 deliberate setup failure/);
  if (label.endsWith("teardown failure")) {
    assert.match(text, /Tests\s+1 passed/);
    assert.match(text, /EACCES|permission denied/);
  }
  assert.deepEqual(
    directories(),
    beforeDirs,
    `${label} leaked temporary clusters`
  );
  assert.deepEqual(
    servers(),
    beforeServers,
    `${label} leaked PostgreSQL processes`
  );
  await portClosed(port);
}
try {
  for (const [index, name] of ["db", "events", "executor"].entries()) {
    const cwd = path.join(root, "packages", name);
    const test = path.join(cwd, "tests/ci09-regression.test.ts");
    fixture(
      test,
      'import { test, expect } from "vitest";\ntest("CI09 sentinel", () => expect(1).toBe(2));\n'
    );
    await invoke(
      `${name} deliberate failure`,
      ["exec", "vitest", "run", "tests/ci09-regression.test.ts"],
      cwd,
      1,
      55632 + index
    );
    writeFileSync(
      test,
      'import { test, expect } from "vitest";\ntest("CI09 sentinel", () => expect(1).toBe(1));\n'
    );
    await invoke(
      `${name} success`,
      ["exec", "vitest", "run", "tests/ci09-regression.test.ts"],
      cwd,
      0,
      55632 + index
    );
    const setup = path.join(cwd, "tests/ci09-setup-failure.ts");
    const config = path.join(cwd, "ci09-regression.config.ts");
    fixture(
      setup,
      'import setup from "./global-setup";\nexport default async () => { const stop = await setup(); try { throw new Error("CI09 deliberate setup failure"); } finally { await stop(); } };\n'
    );
    fixture(
      config,
      'export default { test: { globalSetup: ["./tests/ci09-setup-failure.ts"], pool: "forks" } };\n'
    );
    await invoke(
      `${name} setup failure`,
      [
        "exec",
        "vitest",
        "run",
        "--config",
        "ci09-regression.config.ts",
        "tests/ci09-regression.test.ts",
      ],
      cwd,
      1,
      55632 + index
    );
    writeFileSync(
      setup,
      'import { startPostgres } from "../../../tests/verification/ci-09/postgres";\nexport default async () => { await startPostgres({ port: -1, database: "ci09", prefix: "workflo-ci09-" }); };\n'
    );
    await invoke(
      `${name} startup failure`,
      [
        "exec",
        "vitest",
        "run",
        "--config",
        "ci09-regression.config.ts",
        "tests/ci09-regression.test.ts",
      ],
      cwd,
      1,
      55632 + index
    );
    writeFileSync(
      setup,
      `import { startPostgres } from "../../../tests/verification/ci-09/postgres";
import { chmod, rm } from "node:fs/promises";
export default async () => {
  const pg = await startPostgres({ port: ${55632 + index}, database: "ci09_cleanup", prefix: "workflo-ci09-" });
  return async () => {
    await chmod(pg.directory, 0o500);
    try { await pg.stop(); }
    finally { await chmod(pg.directory, 0o700); await rm(pg.directory, { recursive: true, force: true }); }
  };
};\n`
    );
    await invoke(
      `${name} teardown failure`,
      [
        "exec",
        "vitest",
        "run",
        "--config",
        "ci09-regression.config.ts",
        "tests/ci09-regression.test.ts",
      ],
      cwd,
      1,
      55632 + index
    );
    unlinkSync(test);
    unlinkSync(setup);
    unlinkSync(config);
    fixtures.splice(0);
  }
  console.log("CI09: 15 process-exit and cleanup cases passed");
} finally {
  for (const filename of fixtures)
    if (existsSync(filename)) unlinkSync(filename);
}
