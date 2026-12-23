// Yaquen engines client. Works in Node 20+ and modern browsers (fetch, FormData, WebCrypto Ed25519).
// No dependency. Documents go to the service over HTTPS and are never stored there.

const enc = new TextEncoder();

function b64urlToBytes(s) {
  const b64 = s.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (s.length % 4)) % 4);
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

export class YaquenError extends Error {
  constructor(status, code, detail) {
    super(`${status} ${code}`);
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

/**
 * Verify a licence offline with the public key (no network). Returns the payload or throws YaquenError.
 * Format: YQ1.<base64url JSON>.<base64url Ed25519 signature over "YQ1.<payload>">.
 */
export async function verifyLicence(token, publicKeyB64, { now = Date.now() / 1000, device } = {}) {
  const parts = String(token).trim().split(".");
  if (parts.length !== 3 || parts[0] !== "YQ1") throw new YaquenError(0, "licence_malformed");
  const key = await crypto.subtle.importKey("raw", b64urlToBytes(publicKeyB64), { name: "Ed25519" }, false, ["verify"]);
  const ok = await crypto.subtle.verify({ name: "Ed25519" }, key, b64urlToBytes(parts[2]), enc.encode(`YQ1.${parts[1]}`));
  if (!ok) throw new YaquenError(0, "licence_bad_signature");
  const p = JSON.parse(new TextDecoder().decode(b64urlToBytes(parts[1])));
  if (now >= Number(p.exp)) throw new YaquenError(0, "licence_expired");
  if (p.dev && device !== undefined && p.dev !== device) throw new YaquenError(0, "licence_other_device");
  return p;
}

export class Client {
  /**
   * @param {object} o
   * @param {string} o.baseUrl  e.g. "https://api.example.com"
   * @param {string} [o.licenceKey]
   * @param {string} [o.session]  from verifyCode() (free trial)
   * @param {(state: "waking"|"ready") => void} [o.onWake]  called when the free server is starting up
   */
  constructor({ baseUrl, licenceKey, session, onWake, fetchImpl } = {}) {
    if (!baseUrl) throw new Error("baseUrl required");
    this.baseUrl = baseUrl.replace(/\/$/, "");
    this.licenceKey = licenceKey;
    this.session = session;
    this.onWake = onWake;
    this.fetch = fetchImpl || globalThis.fetch.bind(globalThis);
  }

  /** Free hosting sleeps after 15 idle minutes; the first call can take up to about a minute. */
  async wake({ tries = 20, delayMs = 3000 } = {}) {
    for (let i = 0; i < tries; i++) {
      try {
        const r = await this.fetch(`${this.baseUrl}/health`, { cache: "no-store" });
        if (r.ok) {
          if (i > 0 && this.onWake) this.onWake("ready");
          return true;
        }
      } catch (_) { /* still starting */ }
      if (i === 0 && this.onWake) this.onWake("waking");
      await new Promise((res) => setTimeout(res, delayMs));
    }
    return false;
  }

  _headers(extra = {}) {
    const h = { ...extra };
    if (this.licenceKey) h["X-Licence-Key"] = this.licenceKey;
    else if (this.session) h["X-Session"] = this.session;
    return h;
  }

  async _call(path, init, as = "json") {
    const r = await this.fetch(`${this.baseUrl}${path}`, init);
    if (!r.ok) {
      let body = {};
      try { body = await r.json(); } catch (_) { /* not JSON */ }
      throw new YaquenError(r.status, body.error || `http_${r.status}`, body);
    }
    const report = r.headers.get("x-yq-report");
    const decoded = report ? JSON.parse(new TextDecoder().decode(b64urlToBytes(report))) : null;
    if (as === "json") return r.json();
    return { data: new Uint8Array(await r.arrayBuffer()), report: decoded, type: r.headers.get("content-type") };
  }

  _json(path, body) {
    return this._call(path, { method: "POST", headers: this._headers({ "Content-Type": "application/json" }), body: JSON.stringify(body) });
  }

  _file(path, file, fields = {}, name = "upload") {
    const fd = new FormData();
    fd.append("file", file instanceof Blob ? file : new Blob([file]), name);
    for (const [k, v] of Object.entries(fields)) fd.append(k, typeof v === "string" ? v : JSON.stringify(v));
    return this._call(path, { method: "POST", headers: this._headers(), body: fd }, "file");
  }

  // Free trial: email code
  startTrial(email, lang = "en") { return this._json("/v1/auth/start", { email, lang }); }
  async verifyCode(challenge, code, device) {
    const r = await this._json("/v1/auth/verify", { challenge, code, device });
    this.session = r.session;
    return r.session;
  }

  // Engines
  mirrorOffice(file, { scope = "auto", lang = "auto" } = {}) { return this._file("/v1/office/mirror", file, { scope, lang }, "document"); }
  remediatePdf(file, { output = "pdf", title = "", alt = {} } = {}) { return this._file("/v1/pdf/remediate", file, { output, title, alt }, "document.pdf"); }
  checkPdf(file) { return this._call("/v1/pdf/check", { method: "POST", body: (() => { const f = new FormData(); f.append("file", new Blob([file]), "d.pdf"); return f; })() }); }
  maskText(text, kinds) { return this._json("/v1/pii/mask", kinds ? { text, kinds } : { text }); }
  unmaskText(text, vault) { return this._json("/v1/pii/unmask", { text, vault }); }
  /** Resolves to { data, vault, counts, name, type }: keep the vault to restore the values with unmaskText(). */
  async maskFile(file) {
    const r = await this._file("/v1/pii/mask-file", file, {}, "document");
    const j = JSON.parse(new TextDecoder().decode(r.data));
    return { data: Uint8Array.from(atob(j.file), (c) => c.charCodeAt(0)), vault: j.vault, counts: j.counts, name: j.name, type: j.media };
  }
  renderReceipt(receipt) {
    return this._call("/v1/receipt/render", { method: "POST", headers: this._headers({ "Content-Type": "application/json" }), body: JSON.stringify(receipt) }, "file");
  }
  activate(device) { return this._json("/v1/licence/activate", { key: this.licenceKey, device }); }
}

/** ESC/POS helpers for sending the rendered bytes to a printer. */
export const escpos = {
  INIT: Uint8Array.of(0x1b, 0x40),
  CUT: Uint8Array.of(0x1d, 0x56, 0x42, 0x00),
  /** Concatenate byte arrays. */
  concat(...parts) {
    const n = parts.reduce((a, p) => a + p.length, 0);
    const out = new Uint8Array(n);
    let o = 0;
    for (const p of parts) { out.set(p, o); o += p.length; }
    return out;
  },
  /** Split a job into chunks (some Bluetooth printers accept at most ~512 bytes per write). */
  chunks(bytes, size = 512) {
    const out = [];
    for (let i = 0; i < bytes.length; i += size) out.push(bytes.subarray(i, i + size));
    return out;
  },
};
