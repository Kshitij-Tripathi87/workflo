import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const cache = path.resolve(root, "../.cache-m1/qualification-browser");
const { chromium } = await import(pathToFileURL(path.join(cache, "node_modules/playwright-core/index.mjs")));
const fixture = JSON.parse(await readFile(path.join(cache, "action.json"), "utf8"));
const dashboard = path.join(root, "apps/dashboard");
const origin = "http://127.0.0.1:34581";
const server = spawn(process.execPath, ["node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", "34581"], {
  cwd: dashboard,
  stdio: "inherit",
});

let browser;
try {
  for (let attempt = 0; ; attempt++) {
    let ready = false;
    try {
      ready = (await fetch(origin + "/assurance")).ok;
    } catch {
      if (server.exitCode !== null) throw new Error("Dashboard server exited");
    }
    if (ready) break;
    if (attempt === 30) throw new Error("Dashboard server did not start");
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  browser = await chromium.launch({ channel: "msedge", headless: true });
  const page = await browser.newPage();
  const id = fixture.action.action_id;
  let rejectReceipt = false;
  await page.route("**/v2/assurance/actions/**", async (route) => {
    assert.equal(route.request().headers().authorization, "Bearer fixture-only");
    const url = new URL(route.request().url());
    if (url.pathname === `/v2/assurance/actions/${id}`) {
      await route.fulfill({ json: fixture.action });
    } else if (url.pathname === `/v2/assurance/actions/${id}/receipt`) {
      await route.fulfill(rejectReceipt ? { status: 503, json: { error: { code: "DEPLOYMENT_RECEIPT_UNAVAILABLE" } } }
        : { json: fixture.receipt });
    } else {
      await route.fulfill({ status: 404 });
    }
  });
  await page.goto(origin + "/assurance");
  await page.getByLabel("Action ID").fill(id);
  await page.getByLabel("Workflo access token").fill("fixture-only");
  const load = page.getByRole("button", { name: "Load or refresh action" });
  await load.click();
  await page.getByRole("heading", { name: id }).waitFor();
  await page.getByText("Verified by Workflo", { exact: true }).waitFor();
  await page.getByText("consistent", { exact: true }).waitFor();
  await page.getByText(fixture.action.image_qa.report_digest, { exact: true }).waitFor();
  await page.getByText("image_qa_verified", { exact: true }).waitFor();
  rejectReceipt = true;
  await load.click();
  await page.getByText("Unavailable to this session", { exact: true }).waitFor();
  await page.getByText("consistent", { exact: true }).waitFor();
  console.log("Built dashboard rendered persisted PostgreSQL action, QA and validated receipt fixtures.");
  console.log("A receipt error remained separate from the reconciliation decision.");
} finally {
  await browser?.close();
  server.kill();
}
