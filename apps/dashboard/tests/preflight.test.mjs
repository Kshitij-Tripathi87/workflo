import { randomBytes } from "node:crypto";
import assert from "node:assert/strict";
import test from "node:test";
import { configuration } from "../preflight.mjs";

const valid = {
  WORKFLO_DASHBOARD_ORIGIN: "https://example.invalid",
  WORKFLO_CONTROL_ORIGIN: "https://control.invalid",
  WORKFLO_SESSION_DATABASE: "postgres://wf_dashboard@db.invalid/sessions",
  LOGIN_PROXY_KEY_HEX: randomBytes(32).toString("hex"),
  WORKFLO_SESSION_KEY_HEX: randomBytes(32).toString("hex"),
};
test("accept explicit dedicated configuration", () =>
  assert.equal(
    configuration(valid).origin.origin,
    valid.WORKFLO_DASHBOARD_ORIGIN
  ));
for (const name of Object.keys(valid)) {
  test("require " + name, () =>
    assert.throws(() => configuration({ ...valid, [name]: "" }))
  );
}
for (const [name, override] of Object.entries({
  "no plaintext": { WORKFLO_CONTROL_ORIGIN: "http://127.0.0.1:8000" },
  "no owner": {
    WORKFLO_SESSION_DATABASE: "postgres://wf_owner@db.invalid/sessions",
  },
  "no TLS override": {
    WORKFLO_SESSION_DATABASE:
      valid.WORKFLO_SESSION_DATABASE + "?sslmode=disable",
  },
  "no key reuse": { WORKFLO_SESSION_KEY_HEX: valid.LOGIN_PROXY_KEY_HEX },
  "no malformed key": { LOGIN_PROXY_KEY_HEX: "00" },
  "no external local mode": { WORKFLO_LOCAL_TEST: "1" },
  "no production local mode": {
    WORKFLO_LOCAL_TEST: "1",
    PRODUCTION: "true",
    WORKFLO_DASHBOARD_ORIGIN: "http://127.0.0.1:3225",
    WORKFLO_CONTROL_ORIGIN: "http://127.0.0.1:8225",
  },
})) {
  test(name, () =>
    assert.throws(() => configuration({ ...valid, ...override }))
  );
}
