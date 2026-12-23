/**
 * Yaquen engines: trial counter, limits, plan meters, devices, Paddle event ledger and licence revocation list.
 *
 * Deploy: from a new Google Sheet, Extensions > Apps Script, paste this file, run the function "setup" once and copy the
 * GAS_SECRET it prints, then Deploy > New deployment > Web app, Execute as: Me, Who has access: Anyone.
 * Put the /exec URL in the service's GAS_URL and the printed secret in GAS_SECRET.
 *
 * Every request is a POST whose body is JSON {action, ts, ...} and whose query has sig = hex HMAC-SHA256(secret,
 * ts + "." + body). The secret itself never travels. Only keyed hashes reach this script: no email, no name, no document.
 * The rules are those of MemoryStore in yq_platform/store.py.
 */

var SKEW_S = 300;
var DOC_WINDOW_S = 86400;
var MAX_GIVES = 2;
var MAX_LIMIT_ROWS = 2000;
var HEADERS = {
  uses: ["engine", "subject", "device", "doc", "ts", "ref", "state"],
  limits: ["key", "end", "count"],
  plans: ["lid", "used", "ts"],
  devices: ["lid", "device"],
  events: ["id", "ts"],
  revoked: ["key", "note"],
};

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

/** Run once from the editor. Creates the secret, or prints the existing one. */
function setup() {
  var props = PropertiesService.getScriptProperties();
  var secret = props.getProperty("GAS_SECRET");
  if (!secret) {
    secret = (Utilities.getUuid() + Utilities.getUuid()).replace(/-/g, "");
    props.setProperty("GAS_SECRET", secret);
  }
  SpreadsheetApp.getActiveSpreadsheet();
  Logger.log("GAS_SECRET = " + secret);
}

function doGet() {
  return reply_({ ok: true });
}

function handle_(req, now) {
  switch (req.action) {
    case "take": return take_(req, now);
    case "void": return void_(req);
    case "give": return give_(req);
    case "hit": return hit_(req, now);
    case "charge": return charge_(req, now);
    case "activate": return activate_(req);
    case "event_done": return { seen: hasRow_("events", req.id) };
    case "event":
      if (!hasRow_("events", req.id)) sheet_("events").appendRow([req.id, now]);
      return { ok: true };
    case "revoke":
      if (!hasRow_("revoked", req.lid)) sheet_("revoked").appendRow([req.lid, String(req.note || "")]);
      return { ok: true };
  }
  return { error: "bad_action" };
}

// uses: engine | subject | device | doc | ts | ref | state (0 counted, 1 given back by the user, 2 voided: our failure)
function take_(req, now) {
  var sh = sheet_("uses"), rows = data_(sh);
  var per = Number(req.per), max = Number(req.max);
  var bySubject = 0, byDevice = 0, again = false;
  for (var i = 0; i < rows.length; i++) {
    var r = rows[i];
    if (r[0] !== req.engine || Number(r[6]) !== 0 || now - Number(r[4]) >= per) continue;
    if (r[1] === req.subject) bySubject++;
    if (r[2] === req.device) byDevice++;
    if (req.doc && r[1] === req.subject && r[3] === req.doc && now - Number(r[4]) < DOC_WINDOW_S) again = true;
  }
  var used = Math.max(bySubject, byDevice);
  if (again) return { counted: false, used: used, max: max };
  if (used >= max) return { error: "trial_over", used: used, max: max };
  sh.appendRow([req.engine, req.subject, req.device, req.doc || "", now, req.use, 0]);
  return { counted: true, used: used + 1, max: max };
}

function void_(req) {
  var sh = sheet_("uses"), rows = data_(sh);
  for (var i = rows.length - 1; i >= 0; i--) {
    var r = rows[i];
    if (r[0] === req.engine && r[1] === req.subject && r[5] === req.use && Number(r[6]) === 0) {
      sh.getRange(i + 2, 7, 1, 1).setValues([[2]]);
      break;
    }
  }
  return { ok: true };
}

function give_(req) {
  var sh = sheet_("uses"), rows = data_(sh);
  var gives = 0, last = -1;
  for (var i = 0; i < rows.length; i++) {
    var r = rows[i], state = Number(r[6]);
    if (r[0] !== req.engine || r[1] !== req.subject) continue;
    if (state === 1 && r[5] === req.ticket) return { ok: false };
    if (state === 1) gives++;
    if (state === 0) last = i;
  }
  if (gives >= MAX_GIVES || last < 0) return { ok: false };
  sh.getRange(last + 2, 6, 1, 2).setValues([[req.ticket, 1]]);
  return { ok: true };
}

// limits: key | window end | count. All rules of a request are checked first, then all are counted.
function hit_(req, now) {
  var sh = sheet_("limits"), rows = data_(sh), todo = [];
  if (rows.length > MAX_LIMIT_ROWS) {
    rows = rows.filter(function (r) { return Number(r[1]) > now; });
    sh.clearContents();
    sh.appendRow(HEADERS.limits);
    if (rows.length) sh.getRange(2, 1, rows.length, 3).setValues(rows);
  }
  for (var k = 0; k < req.rules.length; k++) {
    var key = req.rules[k][0], max = Number(req.rules[k][1]), per = Number(req.rules[k][2]);
    var at = find_(rows, key), end = now + per, n = 0;
    if (at >= 0 && Number(rows[at][1]) > now) { end = Number(rows[at][1]); n = Number(rows[at][2]); }
    if (n >= max) return { wait: Math.max(1, end - now) };
    todo.push([at, [key, end, n + 1]]);
  }
  todo.forEach(function (t) {
    if (t[0] >= 0) sh.getRange(t[0] + 2, 1, 1, 3).setValues([t[1]]);
    else sh.appendRow(t[1]);
  });
  return { wait: 0 };
}

// plans: licence id | units used | last use. n < 0 gives units back, n = 0 asks whether anything is left.
function charge_(req, now) {
  var n = Number(req.n), max = Number(req.max);
  if (n >= 0 && revoked_(req.keys)) return { error: "revoked" };
  var sh = sheet_("plans"), rows = data_(sh), at = find_(rows, req.lid);
  var used = at >= 0 ? Number(rows[at][1]) : 0;
  if (max && n >= 0 && used + Math.max(n, 1) > max) return { error: "plan_used_up", used: used, max: max };
  used = Math.max(0, used + n);
  if (n !== 0) {
    if (at >= 0) sh.getRange(at + 2, 1, 1, 3).setValues([[req.lid, used, now]]);
    else sh.appendRow([req.lid, used, now]);
  }
  return { used: used };
}

function activate_(req) {
  if (revoked_(req.keys)) return { error: "revoked" };
  var sh = sheet_("devices"), rows = data_(sh), count = 0;
  for (var i = 0; i < rows.length; i++) {
    if (rows[i][0] !== req.lid) continue;
    if (rows[i][1] === req.device) return { ok: true };
    count++;
  }
  if (count >= Number(req.max)) return { ok: false };
  sh.appendRow([req.lid, req.device]);
  return { ok: true };
}

function revoked_(keys) {
  var rows = data_(sheet_("revoked"));
  return keys.some(function (k) { return find_(rows, k) >= 0; });
}

function find_(rows, key) {
  for (var i = 0; i < rows.length; i++) if (rows[i][0] === key) return i;
  return -1;
}

function hasRow_(name, key) {
  return find_(data_(sheet_(name)), key) >= 0;
}

function sheet_(name) {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var sh = ss.getSheetByName(name);
  if (!sh) {
    sh = ss.insertSheet(name);
    sh.appendRow(HEADERS[name]);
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
