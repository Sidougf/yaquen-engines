import { test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import path from "node:path";
import { Client, verifyLicence, escpos, YaquenError } from "../index.js";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");
const py = process.env.PYTHON || path.join(root, ".venv/bin/python");

// Licence issued by the Python service code, verified by this SDK: proves both sides agree on the format.
const made = JSON.parse(execFileSync(py, ["-c", `
import json,time
from yq_platform import licence
priv,pub=licence.new_keypair(); n=int(time.time())
print(json.dumps({"pub":pub,"tok":licence.issue(priv,{"lid":"L1","eng":"receipt","plan":"yearly","sub":"s","iat":n,"exp":n+60,"dev":"D1"})}))
`], { cwd: root }).toString());

test("offline licence check accepts a real licence", async () => {
  const p = await verifyLicence(made.tok, made.pub, { device: "D1" });
  assert.equal(p.eng, "receipt");
});

test("offline licence check refuses tampering, expiry and other devices", async () => {
  const [a, b, c] = made.tok.split(".");
  const forged = [a, b.slice(0, -2) + (b.slice(-2) === "fQ" ? "fR" : "fQ"), c].join(".");
  await assert.rejects(verifyLicence(forged, made.pub), YaquenError);
  await assert.rejects(verifyLicence(made.tok, made.pub, { now: Date.now() / 1000 + 3600 }), /licence_expired/);
  await assert.rejects(verifyLicence(made.tok, made.pub, { device: "D2" }), /licence_other_device/);
});

test("wake retries until the server answers", async () => {
  let n = 0;
  const states = [];
  const fake = async () => { n++; if (n < 3) throw new Error("down"); return { ok: true }; };
  const c = new Client({ baseUrl: "https://x", fetchImpl: fake, onWake: (s) => states.push(s) });
  assert.equal(await c.wake({ delayMs: 1 }), true);
  assert.deepEqual(states, ["waking", "ready"]);
});

test("errors carry the service code", async () => {
  const fake = async () => ({ ok: false, status: 402, json: async () => ({ error: "trial_over" }) });
  const c = new Client({ baseUrl: "https://x", fetchImpl: fake });
  await assert.rejects(c.maskText("a"), (e) => e.code === "trial_over" && e.status === 402);
});

test("escpos chunks", () => {
  const all = escpos.concat(escpos.INIT, new Uint8Array(1000), escpos.CUT);
  assert.equal(escpos.chunks(all).length, 2);
});

const live = process.env.YQ_TEST_URL;
test("live service round trip", { skip: !live }, async () => {
  const c = new Client({ baseUrl: live, licenceKey: process.env.YQ_TEST_KEY });
  assert.equal(await c.wake(), true);
  const m = await c.maskText("mail a@b.dz");
  assert.equal(m.text, "mail [EMAIL_1]");
  assert.equal((await c.unmaskText("[EMAIL_1]", m.vault)).text, "a@b.dz");
  const r = await c.renderReceipt({ items: [{ type: "text", text: "شكرا" }], output: "escpos" });
  assert.deepEqual([...r.data.slice(0, 2)], [0x1b, 0x40]);
});
