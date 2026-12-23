// Trial flow shared by the four sites: wake the free server, email code, then use the engine. No tracking, no cookies.
(function () {
  const cfg = window.YQ_CONFIG || {};
  const T = window.YQ_TEXT || {};
  const engine = document.body.dataset.engine;
  const api = (cfg.api_url || "").replace(/\/$/, "");
  const $ = (id) => document.getElementById(id);
  const say = (msg, err) => { const s = $("status"); s.textContent = msg; s.className = "status" + (err ? " err" : ""); };
  const store = window.sessionStorage;
  let vault = "";  // sealed token map of the last masking; only in this page, never sent anywhere but to "unmask"

  function device() {
    let d = localStorage.getItem("yq_device");
    if (!d) {
      const a = new Uint8Array(16); crypto.getRandomValues(a);
      d = Array.from(a, (b) => b.toString(16).padStart(2, "0")).join("");
      localStorage.setItem("yq_device", d);
    }
    return d;
  }

  async function wake() {
    const banner = $("wake");
    for (let i = 0; i < 25; i++) {
      try {
        const r = await fetch(api + "/health", { cache: "no-store" });
        if (r.ok) { banner.classList.add("hidden"); return true; }
      } catch (_) { /* starting */ }
      banner.classList.remove("hidden");
      await new Promise((r) => setTimeout(r, 3000));
    }
    say(T.down, true);
    return false;
  }

  async function post(path, body, isForm) {
    const headers = {};
    const s = store.getItem("yq_session");
    if (s) headers["X-Session"] = s;
    if (!isForm) headers["Content-Type"] = "application/json";
    const r = await fetch(api + path, { method: "POST", headers, body: isForm ? body : JSON.stringify(body) });
    if (!r.ok) {
      let code = "http_" + r.status;
      try { code = (await r.json()).error || code; } catch (_) { /* not JSON */ }
      throw new Error(code);
    }
    return r;
  }

  function explain(code) { return (T.errors && T.errors[code]) || T.errors.other + " (" + code + ")"; }

  function showStep(n) {
    for (const id of ["step-email", "step-code", "step-use"]) $(id).classList.toggle("hidden", id !== n);
    if ($("restore")) $("restore").classList.toggle("hidden", n !== "step-use");
  }

  async function onEmail(e) {
    e.preventDefault();
    const btn = e.submitter; btn.disabled = true; say(T.sending);
    try {
      if (!(await wake())) return;
      const r = await (await post("/v1/auth/start", { email: $("email").value.trim(), lang: document.documentElement.lang })).json();
      store.setItem("yq_challenge", r.challenge);
      showStep("step-code"); say(T.code_sent); $("code").focus();
    } catch (err) { say(explain(err.message), true); } finally { btn.disabled = false; }
  }

  async function onCode(e) {
    e.preventDefault();
    const btn = e.submitter; btn.disabled = true;
    try {
      const r = await (await post("/v1/auth/verify", { challenge: store.getItem("yq_challenge"), code: $("code").value.trim(), device: device() })).json();
      store.setItem("yq_session", r.session);
      showStep("step-use"); say(T.ready);
    } catch (err) { say(explain(err.message), true); } finally { btn.disabled = false; }
  }

  function download(blob, name) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
  }

  function reportLine(r) {
    const h = r.headers.get("x-yq-report");
    if (!h) return "";
    const rep = JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(h.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0))));
    const a = rep.access || {};
    return a.mode === "trial" ? " " + T.left.replace("{left}", a.left) : "";
  }

  function keepVault(v) { vault = v; $("getkey").classList.remove("hidden"); }

  async function onRestore(e) {
    e.preventDefault();
    const btn = e.submitter; btn.disabled = true; say(T.working);
    try {
      const f = $("keyfile").files[0];
      const v = f ? (await f.text()).trim() : vault;
      if (!v) throw new Error("no_vault");
      if (!(await wake())) return;
      const r = await (await post("/v1/pii/unmask", { text: $("answer").value, vault: v })).json();
      $("restored").textContent = r.text; $("restored").classList.remove("hidden");
      say(T.done);
    } catch (err) { say(explain(err.message), true); } finally { btn.disabled = false; }
  }

  async function onUse(e) {
    e.preventDefault();
    const btn = e.submitter; btn.disabled = true; say(T.working);
    try {
      if (!(await wake())) return;
      if (engine === "pii" && $("text").value.trim()) {
        const r = await (await post("/v1/pii/mask", { text: $("text").value })).json();
        $("result").textContent = r.text; $("result").classList.remove("hidden"); keepVault(r.vault);
        say(T.done); return;
      }
      if (engine === "receipt") {
        const lines = $("text").value.split("\n").filter((l) => l.trim());
        const items = lines.map((l) => l.includes("|") ? { type: "pair", label: l.split("|")[0].trim(), value: l.split("|")[1].trim() } : { type: "text", text: l });
        const r = await post("/v1/receipt/render", { items, output: "png", width: Number($("width").value) });
        const img = $("preview"); img.src = URL.createObjectURL(await r.blob()); img.classList.remove("hidden");
        say(T.done); return;
      }
      const f = $("file").files[0];
      if (!f) { say(T.pick, true); return; }
      if (f.size > 10 * 1024 * 1024) { say(explain("too_large"), true); return; }
      const fd = new FormData(); fd.append("file", f);
      let path = "/v1/office/mirror", name = "rtl-" + f.name;
      if (engine === "pdf") { path = "/v1/pdf/remediate"; fd.append("output", $("output").value); name = f.name.replace(/\.pdf$/i, "") + "-accessible." + $("output").value; }
      if (engine === "pii") {
        const j = await (await post("/v1/pii/mask-file", fd, true)).json();
        download(new Blob([Uint8Array.from(atob(j.file), (c) => c.charCodeAt(0))], { type: j.media }), "masked-" + f.name.replace(/\.(pdf|pptx|xlsx)$/i, ".txt"));
        keepVault(j.vault); say(T.done); return;
      }
      const r = await post(path, fd, true);
      download(await r.blob(), name);
      say(T.done + reportLine(r));
    } catch (err) {
      if (/^session_/.test(err.message)) { store.removeItem("yq_session"); showStep("step-email"); }
      say(explain(err.message), true);
    } finally { btn.disabled = false; }
  }

  document.addEventListener("DOMContentLoaded", () => {
    if (!$("step-email")) return;
    $("step-email").addEventListener("submit", onEmail);
    $("step-code").addEventListener("submit", onCode);
    $("step-use").addEventListener("submit", onUse);
    if ($("restore")) {
      $("restore").addEventListener("submit", onRestore);
      $("getkey").addEventListener("click", () => download(new Blob([vault], { type: "text/plain" }), "yaquen-key.txt"));
    }
    if (store.getItem("yq_session")) showStep("step-use");
    wake();
  });
})();
