// Runs gas/Code.gs in Node with in-memory stand-ins for the Apps Script services, then checks the same rules as
// yq_platform.store.MemoryStore. Run: node gas/test/harness.js
const fs = require("fs");
const vm = require("vm");
const crypto = require("crypto");
const assert = require("assert");

const SECRET = "s".repeat(40);
const sheets = {};
function makeSheet() {
  const rows = [];
  return {
    rows,
    appendRow: (r) => rows.push(r.slice()),
    getLastRow: () => rows.length,
    getLastColumn: () => Math.max(...rows.map((r) => r.length)),
    getRange: (row, col, nr, nc) => ({
      getValues: () => rows.slice(row - 1, row - 1 + nr).map((r) => { const o = r.slice(col - 1, col - 1 + nc); while (o.length < nc) o.push(""); return o; }),
      setValues: (vals) => vals.forEach((v, i) => v.forEach((x, j) => { rows[row - 1 + i][col - 1 + j] = x; })),
    }),
  };
}
const ctx = {
  PropertiesService: { getScriptProperties: () => ({ getProperty: () => SECRET }) },
  LockService: { getScriptLock: () => ({ waitLock() {}, releaseLock() {} }) },
  SpreadsheetApp: { getActiveSpreadsheet: () => ({
    getSheetByName: (n) => sheets[n] || null,
    insertSheet: (n) => (sheets[n] = makeSheet()),
  }) },
  Utilities: {
    Charset: { UTF_8: "utf8" },
    computeHmacSha256Signature: (text, key) => Array.from(crypto.createHmac("sha256", key).update(text, "utf8").digest()).map((b) => (b > 127 ? b - 256 : b)),
  },
  ContentService: { MimeType: { JSON: "json" }, createTextOutput: (s) => ({ setMimeType: () => JSON.parse(s) }) },
  Date, JSON, Math, Number, String,
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(__dirname + "/../Code.gs", "utf8"), ctx);

function call(action, extra, opts = {}) {
  const ts = String(opts.ts ?? Math.floor(Date.now() / 1000));
  const body = JSON.stringify({ action, ts, ...extra });
  const sig = opts.sig ?? crypto.createHmac("sha256", SECRET).update(ts + "." + body).digest("hex");
  return ctx.doPost({ postData: { contents: body }, parameter: { sig } });
}
const lim = { max: 3, per: 315360000 };

assert.deepStrictEqual(call("take", { engine: "office", subject: "s", device: "d", doc: "a", ...lim }), { counted: true, used: 1, max: 3 });
assert.deepStrictEqual(call("take", { engine: "office", subject: "s", device: "d", doc: "a", ...lim }), { counted: false, used: 1, max: 3 });
call("take", { engine: "office", subject: "s", device: "d", doc: "b", ...lim });
call("take", { engine: "office", subject: "s", device: "d", doc: "c", ...lim });
assert.strictEqual(call("take", { engine: "office", subject: "s", device: "d", doc: "e", ...lim }).error, "trial_over");
assert.strictEqual(call("take", { engine: "office", subject: "other", device: "d", doc: "f", ...lim }).error, "trial_over", "device shares the limit");
assert.deepStrictEqual(call("give", { engine: "office", subject: "s", ticket: "t1" }), { ok: true });
assert.deepStrictEqual(call("give", { engine: "office", subject: "s", ticket: "t1" }), { ok: false }, "same ticket twice");
assert.strictEqual(call("take", { engine: "office", subject: "s", device: "d", doc: "g", ...lim }).counted, true);
assert.deepStrictEqual(call("event", { id: "evt_1" }), { seen: false });
assert.deepStrictEqual(call("event", { id: "evt_1" }), { seen: true });
assert.deepStrictEqual(call("revoked", { lid: "L1" }), { revoked: false });
sheets.revoked.appendRow(["L1", "refund"]);
assert.deepStrictEqual(call("revoked", { lid: "L1" }), { revoked: true });
assert.strictEqual(call("event", { id: "x" }, { sig: "00" }).error, "bad_sig");
assert.strictEqual(call("event", { id: "x" }, { ts: 1 }).error, "stale");
for (const r of sheets.uses.rows) assert.ok(!String(r).includes("@"), "no email stored");
console.log("gas harness: all checks passed");
