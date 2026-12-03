import { describe, expect, it } from "vitest";
import { LocalTestRunner } from "./helpers";

async function withTimeout<T>(promise: Promise<T>, timeoutMs = 1_000): Promise<T> {
  return Promise.race([
    promise,
    new Promise<never>((_, reject) =>
      setTimeout(() => reject(new Error(`timed out after ${timeoutMs}ms`)), timeoutMs),
    ),
  ]);
}

describe("LocalTestRunner spawn wait", () => {
  it("returns one stable result to concurrent and late waiters", async () => {
    const runner = new LocalTestRunner();
    const handle = runner.spawn("node", ["-e", "process.stdout.write('done'); process.exit(23)"]);

    const [first, second] = await withTimeout(Promise.all([handle.wait(), handle.wait()]));
    const late = await withTimeout(handle.wait());

    expect(first).toEqual({ code: 23, stdout: "done", stderr: "", signal: null });
    expect(second).toEqual(first);
    expect(late).toEqual(first);
  });

  it("preserves a spawn error for every waiter", async () => {
    const runner = new LocalTestRunner();
    const handle = runner.spawn(process.execPath, [], { cwd: "C:\\workflo-directory-that-does-not-exist" });

    await expect(withTimeout(handle.wait())).rejects.toBeInstanceOf(Error);
    await expect(withTimeout(handle.wait())).rejects.toBeInstanceOf(Error);
  });
});
