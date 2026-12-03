import { fork } from "node:child_process";
import { fileURLToPath } from "node:url";

export interface TestPostgres {
  pid: number;
  directory: string;
  stop(): Promise<void>;
}

// embedded-postgres installs async-exit-hook in its importer. Keep that hook
// outside Vitest: it must never replace the test runner's exit status.
export async function startPostgres(options: {
  port: number;
  database: string;
  prefix: string;
}): Promise<TestPostgres> {
  const child = fork(
    fileURLToPath(new URL("./postgres-child.mjs", import.meta.url)),
    [String(options.port), options.database, options.prefix],
    {
      cwd: process.cwd(),
      detached: process.platform !== "win32",
      stdio: ["ignore", "ignore", "pipe", "ipc"],
      execArgv: [],
    }
  );
  let diagnostic = "";
  let failure: Error | undefined;
  let exited = false;
  let exitCode: number | null = null;
  const exit = new Promise<void>(resolve => {
    child.once("error", error => {
      failure = error;
      exited = true;
      resolve();
    });
    child.once("exit", (code, signal) => {
      exited = true;
      exitCode = code;
      if (signal)
        failure ??= new Error(`PostgreSQL helper terminated by ${signal}`);
      resolve();
    });
  });
  child.stderr?.on("data", (chunk: Buffer) => {
    diagnostic = (diagnostic + chunk.toString()).slice(-4096);
  });
  child.on("message", (message: unknown) => {
    const data = message as { type?: string; message?: string };
    if (data?.type === "error")
      failure = new Error(data.message ?? "PostgreSQL helper failed");
  });

  function terminate(signal: NodeJS.Signals): void {
    if (exited || !child.pid) return;
    try {
      if (process.platform === "win32") child.kill(signal);
      else process.kill(-child.pid, signal);
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code !== "ESRCH") throw error;
    }
  }

  let stopping: Promise<void> | undefined;
  function stop(): Promise<void> {
    return (stopping ??= (async () => {
      let timeout: ReturnType<typeof setTimeout> | undefined;
      try {
        if (!exited && child.connected) child.send({ type: "stop" });
        await Promise.race([
          exit,
          new Promise<never>((_, reject) => {
            timeout = setTimeout(() => {
              failure = new Error("PostgreSQL helper cleanup timed out");
              terminate("SIGKILL");
              reject(failure);
            }, 30_000);
          }),
        ]);
        if (failure) throw failure;
        if (exitCode !== 0)
          throw new Error(
            `PostgreSQL helper exited ${exitCode}: ${diagnostic}`
          );
      } finally {
        if (timeout) clearTimeout(timeout);
      }
    })());
  }

  try {
    return await new Promise<TestPostgres>((resolve, reject) => {
      const timer = setTimeout(
        () => reject(new Error("PostgreSQL helper startup timed out")),
        120_000
      );
      const finish = () => clearTimeout(timer);
      child.once("error", error => {
        finish();
        reject(error);
      });
      child.once("exit", () => {
        finish();
        reject(
          failure ??
            new Error(`PostgreSQL helper exited before ready: ${diagnostic}`)
        );
      });
      child.on("message", (message: unknown) => {
        const data = message as {
          type?: string;
          pid?: number;
          directory?: string;
        };
        if (data?.type === "error") {
          finish();
          reject(failure);
        }
        if (
          data?.type === "ready" &&
          typeof data.pid === "number" &&
          typeof data.directory === "string"
        ) {
          finish();
          resolve({ pid: data.pid, directory: data.directory, stop });
        }
      });
    });
  } catch (error) {
    try {
      await stop();
    } catch (cleanupError) {
      throw new AggregateError(
        [error, cleanupError],
        "PostgreSQL startup/cleanup failed"
      );
    }
    throw error;
  }
}
