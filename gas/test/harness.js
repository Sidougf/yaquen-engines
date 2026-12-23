// Runs gas/Code.gs in Node with in-memory stand-ins for the Apps Script services, then checks the same rules as
// yq_platform.store.MemoryStore. Run: node gas/test/harness.js
const fs = require("fs");
const vm = require("vm");
const crypto = require("crypto");
const assert = require("assert");

const SECRET = "s".repeat(40);
let stored = null, logged = "";
const sheets = {};
function makeSheet() {
  const rows = [];
  return {
    rows,
    appendRow: (r) => rows.push(r.slice()),
    clearContents: () => { rows.length = 0; },
    getLastRow: () => rows.length,
    getLastColumn: () => Math.max(...rows.map((r) => r.length)),
    getRange: (row, col, nr, nc) => ({
      getValues: () => rows.slice(row - 1, row - 1 + nr).map((r) => { const o = r.slice(col - 1, col - 1 + nc); while (o.length < nc) o.push(""); return o; }),
      setValues: (vals) => vals.forEach((v, i) => { rows[row - 1 + i] = rows[row - 1 + i] || []; v.forEach((x, j) => { rows[row - 1 + i][col - 1 + j] = x; }); }),
    }),
  };
}
const ctx = {
  PropertiesService: { getScriptProperties: () => ({ getProperty: () => stored, setProperty: (_k, v) => { stored = v; } }) },
  LockService: { getScriptLock: () => ({ waitLock() {}, releaseLock() {} }) },
  SpreadsheetApp: { getActiveSpreadsheet: () => ({
    getSheetByName: (n) => sheets[n] || null,
    insertSheet: (n) => (sheets[n] = makeSheet()),
  }) },
  Logger: { log: (m) => { logged = m; } },
  Utilities: {
    getUuid: () => crypto.randomUUID(),
    Charset: { UTF_8: "utf8" },
    computeHmacSha256Signature: (text, key) => Array.from(crypto.createHmac("sha256", key).update(text, "utf8").digest()).map((b) => (b > 127 ? b - 256 : b)),
  },
  ContentService: { MimeType: { JSON: "json" }, createTextOutput: (s) => ({ setMimeType: () => JSON.parse(s) }) },
  Date, JSON, Math, Number, String,
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(__dirname + "/../Code.gs", "utf8"), ctx);

assert.strictEqual(ctx.doPost({ postData: { contents: "{}" }, parameter: {} }).error, "not_configured");
ctx.setup();
assert.ok(/^[0-9a-f]{64}$/.test(stored) && logged.includes(stored), "setup makes a long secret and prints it");
const made = stored; ctx.setup();
assert.strictEqual(stored, made, "setup twice keeps the secret");
stored = SECRET;

function call(action, extra, opts = {}) {
  const ts = String(opts.ts ?? Math.floor(Date.now() / 1000));
  const body = JSON.stringify({ action, ts, ...extra });
  const sig = opts.sig ?? crypto.createHmac("sha256", SECRET).update(ts + "." + body).digest("hex");
  return ctx.doPost({ postData: { contents: body }, parameter: { sig } });
}
let n = 0;
const lim = { max: 3, per: 315360000 };

assert.deepStrictEqual(call("take", { use: "u" + ++n, engine: "office", subject: "s", device: "d", doc: "a", ...lim }), { counted: true, used: 1, max: 3 });
assert.deepStrictEqual(call("take", { use: "u" + ++n, engine: "office", subject: "s", device: "d", doc: "a", ...lim }), { counted: false, used: 1, max: 3 });
call("take", { use: "u" + ++n, engine: "office", subject: "s", device: "d", doc: "b", ...lim });
call("take", { use: "u" + ++n, engine: "office", subject: "s", device: "d", doc: "c", ...lim });
assert.strictEqual(call("take", { use: "u" + ++n, engine: "office", subject: "s", device: "d", doc: "e", ...lim }).error, "trial_over");
assert.strictEqual(call("take", { use: "u" + ++n, engine: "office", subject: "other", device: "d", doc: "f", ...lim }).error, "trial_over", "device shares the limit");
assert.deepStrictEqual(call("give", { use: "u" + ++n, engine: "office", subject: "s", ticket: "t1" }), { ok: true });
assert.deepStrictEqual(call("give", { use: "u" + ++n, engine: "office", subject: "s", ticket: "t1" }), { ok: false }, "same ticket twice");
assert.strictEqual(call("take", { use: "u" + ++n, engine: "office", subject: "s", device: "d", doc: "g", ...lim }).counted, true);
// a failure of ours gives the place back and is not one of the user's two give-backs
assert.strictEqual(call("take", { engine: "pdf", subject: "v", device: "dv", doc: "a", use: "U1", ...lim }).used, 1);
call("void", { engine: "pdf", subject: "v", use: "U1" });
assert.deepStrictEqual(call("take", { engine: "pdf", subject: "v", device: "dv", doc: "a", use: "U2", ...lim }), { counted: true, used: 1, max: 3 });
// limits: all rules or none
const rules = [["a", 2, 60], ["b", 3, 60]];
assert.deepStrictEqual([1, 2].map(() => call("hit", { rules }).wait), [0, 0]);
assert.ok(call("hit", { rules }).wait > 0);
assert.strictEqual(sheets.limits.rows.find((r) => r[0] === "b")[2], 2, "a refused request counts nothing");
sheets.limits.rows.find((r) => r[0] === "a")[1] = 1;
assert.strictEqual(call("hit", { rules }).wait, 0, "a new window starts");
for (let i = 0; i < 2001; i++) sheets.limits.rows.push(["old" + i, 1, 1]);
assert.strictEqual(call("hit", { rules: [["c", 1, 60]] }).wait, 0);
assert.ok(sheets.limits.rows.length < 10 && sheets.limits.rows[0][0] === "key", "expired rows are dropped");
// plans
const lic = { lid: "L1", keys: ["L1", "T1", "S1"] };
assert.strictEqual(call("charge", { ...lic, n: 0, max: 10 }).used, 0);
assert.strictEqual(call("charge", { ...lic, n: 9, max: 10 }).used, 9);
assert.strictEqual(call("charge", { ...lic, n: 2, max: 10 }).error, "plan_used_up");
assert.strictEqual(call("charge", { ...lic, n: 1, max: 10 }).used, 10);
assert.strictEqual(call("charge", { ...lic, n: 0, max: 10 }).error, "plan_used_up");
assert.strictEqual(call("charge", { ...lic, n: -1, max: 0 }).used, 9);
// devices
assert.deepStrictEqual(["d1", "d2", "d3", "d1"].map((device) => call("activate", { ...lic, device, max: 2 }).ok), [true, true, false, true]);
// events and revocation (by licence, transaction or subscription)
assert.deepStrictEqual(call("event_done", { id: "evt_1" }), { seen: false });
call("event", { id: "evt_1" });
assert.deepStrictEqual(call("event_done", { id: "evt_1" }), { seen: true });
call("revoke", { lid: "S1", note: "subscription canceled" });
assert.strictEqual(call("charge", { ...lic, n: 0, max: 0 }).error, "revoked");
assert.strictEqual(call("activate", { ...lic, device: "d1", max: 2 }).error, "revoked");
assert.strictEqual(call("nope", {}).error, "bad_action");
assert.strictEqual(call("event", { id: "x" }, { sig: "00" }).error, "bad_sig");
assert.strictEqual(call("event", { id: "x" }, { ts: 1 }).error, "stale");
for (const r of sheets.uses.rows) assert.ok(!String(r).includes("@"), "no email stored");
console.log("gas harness: all checks passed");
