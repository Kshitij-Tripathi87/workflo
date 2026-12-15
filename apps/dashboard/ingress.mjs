import { preflight } from "./preflight.mjs";
// Direct socket boundary. Never infer an end user's address from HTTP fields.
import { AsyncLocalStorage } from "node:async_hooks";
import { readFileSync } from "node:fs";
import { createServer as http } from "node:http";
import { createServer as https } from "node:https";
import next from "next";

const origin = await preflight();
const secure = origin.protocol === "https:";
if (!secure && (origin.protocol !== "http:" || origin.hostname !== "127.0.0.1"))
  throw Error("Plain HTTP is limited to local testing");
const hostname = secure
  ? (process.env.WORKFLO_BIND ?? "127.0.0.1")
  : "127.0.0.1";
const port = Number(origin.port || (secure ? 443 : 80));
const peer = new AsyncLocalStorage();
globalThis[Symbol.for("workflo.socket")] = peer;
const app = next({ dev: false, hostname, port });
await app.prepare();
const handle = app.getRequestHandler();
function receive(req, res) {
  if (req.headers.host !== origin.host || !req.socket.remoteAddress) {
    res.writeHead(400).end();
    return;
  }
  for (const name of Object.keys(req.headers)) {
    if (
      name === "forwarded" ||
      name.startsWith("x-forwarded-") ||
      name === "x-real-ip" ||
      name === "x-workflo-login"
    )
      delete req.headers[name];
  }
  peer.run(req.socket.remoteAddress, () => handle(req, res));
}
const server = secure
  ? https(
      {
        key: readFileSync(process.env.WORKFLO_TLS_KEY_FILE),
        cert: readFileSync(process.env.WORKFLO_TLS_CERT_FILE),
        minVersion: "TLSv1.2",
      },
      receive
    )
  : http(receive);
server.listen(port, hostname);
