/**
 * Yaquen engines: trial counter, Paddle event ledger and licence revocation list.
 *
 * Deploy: Extensions > Apps Script from a new Google Sheet, paste this file, set the script property GAS_SECRET
 * (Project Settings > Script properties), then Deploy > New deployment > Web app, Execute as: Me,
 * Who has access: Anyone. Put the /exec URL in the service's GAS_URL and the same secret in GAS_SECRET.
 *
 * Every request is a POST whose body is JSON {action, ts, ...} and whose query has sig = hex HMAC-SHA256(secret,
 * ts + "." + body). Only keyed hashes reach this script: no email, no name, no document.
 */

var SKEW_S = 300;
var DOC_WINDOW_S = 86400;
var MAX_GIVES = 2;

function doPost(e) {
  try {
    var body = (e && e.postData && e.postData.contents) || "";
    var sig = (e && e.parameter && e.parameter.sig) || "";
    var secret = PropertiesService.getScriptProperties().getProperty("GAS_SECRET");
    if (!secret || secret.length < 32) return reply_({ error: "not_configured" });
    var req = JSON.parse(body);
    var now = Math.floor(Date.now() / 1000);
    if (Math.abs(now - Number(req.ts)) > SKEW_S) return reply_({ error: "stale" });
    if (!safeEqual_(hmacHex_(secret, String(req.ts) + "." + body), sig)) return reply_({ error: "bad_sig" });
    var lock = LockService.getScriptLock();
    lock.waitLock(20000);
    try {
      return reply_(handle_(req, now));
    } finally {
      lock.releaseLock();
    }
  } catch (err) {
    return reply_({ error: "bad_request" });
  }
}

function doGet() {
  return reply_({ ok: true });
}

function handle_(req, now) {
  if (req.action === "take") return take_(req, now);
  if (req.action === "give") return give_(req);
  if (req.action === "event") return event_(req, now);
  if (req.action === "revoked") return { revoked: hasRow_("revoked", 0, req.lid) };
  return { error: "bad_action" };
}

// uses: engine | subject | device | doc | ts | ticket | given
function take_(req, now) {
  var sh = sheet_("uses", ["engine", "subject", "device", "doc", "ts", "ticket", "given"]);
  var rows = data_(sh);
  var per = Number(req.per), max = Number(req.max);
  var bySubject = 0, byDevice = 0;
  for (var i = 0; i < rows.length; i++) {
    var r = rows[i];
    if (r[0] !== req.engine || r[6] === 1 || now - Number(r[4]) >= per) continue;
    if (r[1] === req.subject) bySubject++;
    if (r[2] === req.device) byDevice++;
    if (req.doc && r[1] === req.subject && r[3] === req.doc && now - Number(r[4]) < DOC_WINDOW_S) {
      return { counted: false, used: Math.max(bySubject, byDevice), max: max };
    }
  }
  var used = Math.max(bySubject, byDevice);
  if (used >= max) return { error: "trial_over", used: used, max: max };
  sh.appendRow([req.engine, req.subject, req.device, req.doc || "", now, "", 0]);
  return { counted: true, used: used + 1, max: max };
}

function give_(req) {
  var sh = sheet_("uses", ["engine", "subject", "device", "doc", "ts", "ticket", "given"]);
  var rows = data_(sh);
  var gives = 0, last = -1;
  for (var i = 0; i < rows.length; i++) {
    var r = rows[i];
    if (r[0] !== req.engine || r[1] !== req.subject) continue;
    if (r[5] === req.ticket) return { ok: false };
    if (r[6] === 1) gives++;
    else last = i;
  }
  if (gives >= MAX_GIVES || last < 0) return { ok: false };
  sh.getRange(last + 2, 6, 1, 2).setValues([[req.ticket, 1]]);
  return { ok: true };
}

function event_(req, now) {
  var sh = sheet_("events", ["id", "ts"]);
  if (hasRow_("events", 0, req.id)) return { seen: true };
  sh.appendRow([req.id, now]);
  return { seen: false };
}

function hasRow_(name, col, value) {
  var rows = data_(sheet_(name, name === "revoked" ? ["lid", "note"] : ["id", "ts"]));
  for (var i = 0; i < rows.length; i++) if (rows[i][col] === value) return true;
  return false;
}

function sheet_(name, header) {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var sh = ss.getSheetByName(name);
  if (!sh) {
    sh = ss.insertSheet(name);
    sh.appendRow(header);
  }
  return sh;
}

function data_(sh) {
  var n = sh.getLastRow();
  if (n < 2) return [];
  return sh.getRange(2, 1, n - 1, sh.getLastColumn()).getValues();
}

function hmacHex_(secret, text) {
  var raw = Utilities.computeHmacSha256Signature(text, secret, Utilities.Charset.UTF_8);
  return raw.map(function (b) { return ((b + 256) % 256).toString(16).padStart(2, "0"); }).join("");
}

function safeEqual_(a, b) {
  if (a.length !== b.length) return false;
  var d = 0;
  for (var i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}

function reply_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
