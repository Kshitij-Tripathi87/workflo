import { preflight } from "./preflight.mjs";

try {
  await preflight();
  console.log(JSON.stringify({ ready: true }));
} catch {
  console.log(JSON.stringify({ ready: false, failed: "session_store_or_configuration" }));
  process.exitCode = 1;
}
