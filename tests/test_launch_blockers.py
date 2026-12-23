"""Launch blockers of the 23 Dec 2026 audit. Each test failed on commit 56e0935 before its fix."""

import hashlib
import hmac
import io
import json
import os
import re
import subprocess
import sys
import time
import zipfile
import zlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pdf_fixtures import broken_visual_pdf
from test_api import DEVICE, PRIV, PUB, a_docx, cfg, session

from api.main import create_app
from engines.pii import detect, mask
from yq_platform import licence
from yq_platform.mail import OutboxMailer
from yq_platform.store import MemoryStore

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def env():
    out, st = OutboxMailer(), MemoryStore()
    return TestClient(create_app(cfg(), st, out), raise_server_exceptions=False), out, st


def last_code(out):
    return next(w for w in out.sent[-1][2].split() if w.isdigit() and len(w) == 6)


def start(c, email="user@example.com"):
    return c.post("/v1/auth/start", json={"email": email, "lang": "en"})


# ── 1. rate limits ──────────────────────────────────────────────────────────────────────────────────────────────
def test_1_wrong_codes_lock_out_even_the_right_code(env):
    c, out, _ = env
    ch = start(c).json()["challenge"]
    good = last_code(out)
    wrong = "000000" if good != "000000" else "111111"
    codes = [c.post("/v1/auth/verify", json={"challenge": ch, "code": wrong, "device": DEVICE}).status_code for _ in range(200)]
    assert codes.count(400) <= 5 and codes[-1] == 429
    assert c.post("/v1/auth/verify", json={"challenge": ch, "code": good, "device": DEVICE}).status_code == 429


def test_1_new_challenges_do_not_reset_the_address_lock(env):
    c, out, _ = env
    guesses = 0
    for _ in range(3):
        ch = start(c).json()["challenge"]
        for _ in range(6):
            r = c.post("/v1/auth/verify", json={"challenge": ch, "code": "x", "device": DEVICE})
            guesses += r.status_code == 400
    assert guesses <= 10


def test_1_mail_bombing_is_capped_per_address_and_aliases(env):
    c, out, _ = env
    for i in range(50):
        start(c, ["victim@gmail.com", f"victim+{i}@gmail.com", "vic.tim@gmail.com"][i % 3])
    assert len(out.sent) <= 3
    r = start(c, "victim@gmail.com")
    assert r.status_code == 429 and r.json()["error"] == "too_many_requests" and int(r.headers["Retry-After"]) > 0


def test_1_mail_is_capped_per_ip_and_per_day(env):
    c, out, _ = env
    for i in range(50):
        start(c, f"u{i}@example.com")
    assert len(out.sent) <= 10
    out2 = OutboxMailer()
    c2 = TestClient(create_app(cfg(client_ip_header="x-real-ip"), MemoryStore(), out2))
    for i in range(120):
        c2.post("/v1/auth/start", json={"email": f"u{i}@example.com"}, headers={"X-Real-Ip": f"10.0.{i}.1"})
    assert len(out2.sent) <= 80  # below the 100 a day of the free mail plan


def test_1_client_cannot_fake_its_address(env):
    c, out, _ = env
    for i in range(50):
        c.post("/v1/auth/start", json={"email": f"u{i}@example.com"}, headers={"X-Forwarded-For": f"9.9.9.{i}"})
    assert len(out.sent) <= 10


@pytest.mark.parametrize("path", ["/v1/billing/paddle-webhook", "/v1/auth/start", "/v1/licence/activate"])
def test_1_small_routes_refuse_big_bodies(env, path):
    c, _, _ = env
    assert c.post(path, content=b"x" * 600_000, headers={"Content-Type": "application/json"}).status_code == 413


@pytest.mark.parametrize("path", ["/v1/billing/paddle-webhook", "/v1/pii/mask", "/v1/office/mirror"])
def test_1_body_cap_holds_without_content_length(env, path):
    c, _, _ = env

    def chunks():
        for _ in range(200):
            yield b"x" * 100_000

    r = c.post(path, content=chunks(), headers={"Content-Type": "multipart/form-data; boundary=b" if "office" in path else "application/json"})
    assert r.status_code == 413


# ── 2. mail provider ────────────────────────────────────────────────────────────────────────────────────────────
def test_2_old_provider_is_gone_everywhere():
    files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True).stdout.split("\n")
    old = "bre" + "vo"
    hits = [f for f in files if f and (ROOT / f).is_file() and old in (ROOT / f).read_text("utf-8", "ignore").lower()]
    assert hits == []


def test_2_resend_request(monkeypatch):
    from yq_platform import mail

    seen = {}

    class R(io.BytesIO):
        status = 200

    def fake(req, timeout):
        seen.update(url=req.full_url, headers={k.lower(): v for k, v in req.header_items()}, body=json.loads(req.data))
        return R(b"{}")

    monkeypatch.setattr(mail.urllib.request, "urlopen", fake)
    mail.ResendMailer("re_test", "support@getyaquen.com").send("a@b.dz", "S", "T", idem="evt_1")
    assert seen["url"] == "https://api.resend.com/emails"
    assert seen["headers"]["authorization"] == "Bearer re_test" and seen["headers"]["idempotency-key"] == "evt_1"
    assert "urllib" not in seen["headers"]["user-agent"].lower()
    assert seen["body"] == {"from": "Yaquen <support@getyaquen.com>", "to": ["a@b.dz"], "subject": "S", "text": "T"}


# ── 3. production settings ──────────────────────────────────────────────────────────────────────────────────────
PROD = {"ENV": "prod", "TOKEN_SECRET": "t" * 40, "LICENCE_SEED": "s" * 40, "GAS_URL": "https://script.example/exec",
        "GAS_SECRET": "g" * 40, "RESEND_API_KEY": "re_x", "SENDER_EMAIL": "support@getyaquen.com"}


@pytest.mark.parametrize("missing", ["GAS_URL", "GAS_SECRET", "RESEND_API_KEY", "SENDER_EMAIL", "LICENCE_SEED", "TOKEN_SECRET"])
def test_3_prod_refuses_to_start_without(monkeypatch, missing):
    from yq_platform.config import ConfigError, load

    for k in ("LICENCE_SIGNING_KEY", "LICENCE_PUBLIC_KEY"):
        monkeypatch.delenv(k, raising=False)
    for k, v in PROD.items():
        monkeypatch.setenv(k, v)
    create_app(load())
    monkeypatch.delenv(missing)
    with pytest.raises(ConfigError, match=missing):
        create_app(load())


# ── 4. bombs and failed engines ─────────────────────────────────────────────────────────────────────────────────
def docx_with(part, chunk, times):
    b = io.BytesIO(a_docx("نص"))
    with zipfile.ZipFile(b, "a", zipfile.ZIP_DEFLATED) as z, z.open(part, "w") as f:
        for _ in range(times):
            f.write(chunk)
    return b.getvalue()


def docx_body(xml):
    src = zipfile.ZipFile(io.BytesIO(a_docx("نص")))
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for i in src.infolist():
            z.writestr(i.filename, xml if i.filename == "word/document.xml" else src.read(i))
    return b.getvalue()


W = b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'


def pdf_bomb(size):
    c = zlib.compressobj(9)
    data = b"".join(c.compress(b"0 0 m " * 100_000) for _ in range(size // 600_000)) + c.flush()
    out = b"%PDF-1.4\n"
    offs = []
    for n, o in enumerate([b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
                           b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 9 9]/Contents 4 0 R>>",
                           b"<</Filter/FlateDecode/Length %d>>stream\n" % len(data) + data + b"\nendstream"], 1):
        offs.append(len(out))
        out += b"%d 0 obj" % n + o + b"endobj\n"
    x = len(out)
    out += b"xref\n0 5\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offs)
    return out + b"trailer<</Size 5/Root 1 0 R>>startxref\n%d\n%%%%EOF" % x


BOMBS = {
    "zip_250mb": ("/v1/office/mirror", lambda: docx_with("word/media/x.bin", b"\0" * 1_000_000, 250)),
    "zip_60mb": ("/v1/office/mirror", lambda: docx_with("word/media/x.bin", b"\0" * 1_000_000, 60)),
    "xml_nodes": ("/v1/office/mirror", lambda: docx_body(W + b"<w:p/>" * 7_000_000 + b"</w:body></w:document>")),
    "broken_xml": ("/v1/office/mirror", lambda: docx_body(W + b"<w:p>")),
    "pii_zip": ("/v1/pii/mask-file", lambda: docx_with("word/media/x.bin", b"\0" * 1_000_000, 250)),
    "pdf_stream": ("/v1/pdf/remediate", lambda: pdf_bomb(600_000_000)),
    "pdf_garbage": ("/v1/pdf/remediate", lambda: b"%PDF-1.4 garbage"),
}


@pytest.mark.parametrize("name", list(BOMBS))
def test_4_bad_files_give_422_and_cost_no_place(env, name):
    c, out, st = env
    path, make = BOMBS[name]
    engine = path.split("/")[2]
    data = make()
    assert len(data) < 10 * 1024 * 1024
    r = c.post(path, files={"file": ("a.bin", data)}, headers={"X-Session": session(c, out)})
    assert r.status_code == 422, r.text
    assert st.used(engine) == 0


def test_4_give_back_returns_the_place(env):
    c, out, st = env
    s = session(c, out)
    r = c.post("/v1/office/mirror", files={"file": ("a.docx", a_docx())}, headers={"X-Session": s})
    from test_api import report

    assert st.used("office") == 1
    assert c.post("/v1/trial/give-back", json={"ticket": report(r)["access"]["ticket"]}).json()["ok"] is True
    assert st.used("office") == 0
    r = c.post("/v1/office/mirror", files={"file": ("b.docx", a_docx("ب"))}, headers={"X-Session": s})
    assert report(r)["access"]["used"] == 1


def test_4_endless_failures_are_limited(env):
    c, out, _ = env
    s = session(c, out)
    codes = [c.post("/v1/pdf/remediate", files={"file": ("a.pdf", b"%PDF-" + str(i).encode())}, headers={"X-Session": s}).status_code
             for i in range(25)]
    assert codes[0] == 422 and codes[-1] == 429


# ── 5. open check route ─────────────────────────────────────────────────────────────────────────────────────────
def test_5_pdf_check_is_limited_and_survives_a_bomb(env):
    c, _, _ = env
    assert c.post("/v1/pdf/check", files={"file": ("a.pdf", pdf_bomb(600_000_000))}).status_code == 422
    pdf = broken_visual_pdf()
    codes = [c.post("/v1/pdf/check", files={"file": ("a.pdf", pdf)}).status_code for _ in range(15)]
    assert codes[0] == 200 and codes[-1] == 429


# ── 6. PII ──────────────────────────────────────────────────────────────────────────────────────────────────────
def found(text):
    return [(f.kind, f.value) for f in detect(text)]


@pytest.mark.parametrize("text,address,keep", [
    ("Adresse: 12 rue Didouche Mourad, Alger Montant: 500 DA", "12 rue Didouche Mourad, Alger", "Montant: 500 DA"),
    ("Adresse: 12 rue Didouche Mourad, Alger, CIN: AB123456", "12 rue Didouche Mourad, Alger", "CIN: "),
    ("Adresse: 12 rue Didouche Mourad Alger Tél: 0555 12 34 56", "12 rue Didouche Mourad Alger", "Tél: "),
    ("العنوان: حي السلام رقم 5 وهران الهاتف: 0555123456", "حي السلام رقم 5 وهران", "الهاتف: "),
    ("العنوان: حي السلام، وهران، المهنة: مهندس", "حي السلام، وهران", "المهنة: مهندس"),
    ("العنوان: شارع النصر 7 الاسم: كريم حداد", "شارع النصر 7", "الاسم: "),
    ("Address: 5 Main Street, Dubai | Order: 991", "5 Main Street, Dubai", "Order: 991"),
    ("12 rue des Frères, Oran Référence: X9", "12 rue des Frères", "Référence: X9"),
])
def test_6_address_stops_at_the_next_field(text, address, keep):
    assert ("ADDRESS", address) in found(text), found(text)
    assert keep in mask(text).text


def test_6_id_value_stops_at_the_next_field():
    assert found("CIN: AB123456 TEL: 0555 12 34 56") == [("NATIONAL_ID", "AB123456"), ("PHONE", "0555 12 34 56")]


def test_6_bare_18_digits_are_not_an_id():
    assert found("Commande 109876543210987654 livrée") == []
    assert found("NIN: 109876543210987654") == [("NATIONAL_ID", "109876543210987654")]


def test_6_mask_file_returns_a_usable_vault(env):
    c, out, _ = env
    text = "\n".join(f"mail u{i}@example.dz" for i in range(3000))
    r = c.post("/v1/pii/mask-file", files={"file": ("a.txt", text.encode())}, headers={"X-Session": session(c, out)})
    assert sum(len(k) + len(v) for k, v in r.headers.items()) < 8000, "a proxy refuses big headers"
    import base64

    j = r.json()
    masked = base64.b64decode(j["file"]).decode()
    assert "u7@example.dz" not in masked
    assert c.post("/v1/pii/unmask", json={"text": masked, "vault": j["vault"]}).json()["text"] == text


def test_6_bad_vault_is_a_400(env):
    c, _, _ = env
    for v in ("V1.a", "V1.é", "nope"):
        assert c.post("/v1/pii/unmask", json={"text": "x", "vault": v}).status_code == 400


def test_6_site_has_restore_path_and_honest_limit(tmp_path):
    subprocess.run([sys.executable, str(ROOT / "tools" / "build_sites.py")], check=True, capture_output=True,
                   env={**os.environ, "SITES_OUT": str(tmp_path)})
    for lang, word in (("", "CIN"), ("fr/", "libellé"), ("en/", "label")):
        page = (tmp_path / "pii" / lang / "index.html").read_text()
        assert 'id="restore"' in page and word in page.split('id="limits"')[1][:900]
        assert "Resend" in (tmp_path / "pii" / lang / "privacy.html").read_text()


# ── 7. billing ──────────────────────────────────────────────────────────────────────────────────────────────────
def hook(c, ev):
    raw = json.dumps(ev).encode()
    ts = str(int(time.time()))
    sig = hmac.new(b"whsec", f"{ts}:".encode() + raw, hashlib.sha256).hexdigest()
    return c.post("/v1/billing/paddle-webhook", content=raw, headers={"Paddle-Signature": f"ts={ts};h1={sig}"})


def bought(engine="office", plan="pack", txn="txn_1", ev="evt_1", sub=None, browser=None):
    return {"event_id": ev, "event_type": "transaction.completed", "occurred_at":
            time.strftime("%Y-%m-%dT%H:%M:%S.000000Z", time.gmtime()),
            "data": {"id": txn, "customer_id": "ctm_1", "subscription_id": sub, "custom_data": browser,
                     "items": [{"quantity": 1, "price": {"custom_data": {"engine": engine, "plan": plan}}}]}}


@pytest.fixture()
def shop(env, monkeypatch):
    from yq_platform import billing

    monkeypatch.setattr(billing, "customer_email", lambda *_a: "buyer@example.com")
    return env


def key_in(out):
    return next(w for w in out.sent[-1][2].split() if w.startswith("YQ1."))


def use(c, key, i=0):
    return c.post("/v1/office/mirror", files={"file": ("a.docx", a_docx(f"نص {i}"))}, headers={"X-Licence-Key": key})


def test_7_mail_failure_is_retried_until_the_licence_arrives(shop):
    c, out, _ = shop
    real, ev = out.send, bought()

    def down(*_a, **_k):
        raise OSError("mail down")

    out.send = down
    assert hook(c, ev).status_code == 503
    out.send = real
    assert hook(c, ev).status_code == 200 and len(out.sent) == 1
    assert licence.verify(PUB, key_in(out)).covers("office")
    assert hook(c, ev).status_code == 200 and len(out.sent) == 1


def test_7_plan_comes_from_the_price_not_from_the_browser(shop):
    c, out, _ = shop
    hook(c, bought("office", "pack", browser={"engine": "*", "plan": "yearly"}))
    lic = licence.verify(PUB, key_in(out))
    assert (lic.engine, lic.plan) == ("office", "pack")


def test_7_other_products_of_the_account_are_ignored(shop):
    c, out, _ = shop
    ev = bought()
    ev["data"]["items"][0]["price"]["custom_data"] = None
    assert hook(c, ev).status_code == 200 and out.sent == []


@pytest.mark.parametrize("action,status,kind,revoked", [
    ("refund", "approved", "full", True), ("chargeback", "approved", "full", True),
    ("refund", "pending_approval", "full", False), ("refund", "approved", "partial", False), ("credit", "approved", "full", False),
])
def test_7_refund_revokes(shop, action, status, kind, revoked):
    c, out, _ = shop
    hook(c, bought())
    key = key_in(out)
    assert use(c, key).status_code == 200
    ev = {"event_id": "evt_r", "event_type": "adjustment.updated",
          "data": {"action": action, "status": status, "type": kind, "transaction_id": "txn_1"}}
    assert hook(c, ev).status_code == 200
    assert (use(c, key, 1).status_code == 403) is revoked


def test_7_cancelled_subscription_revokes(shop):
    c, out, _ = shop
    hook(c, bought(plan="monthly", sub="sub_1"))
    key = key_in(out)
    assert use(c, key).status_code == 200
    hook(c, {"event_id": "evt_c", "event_type": "subscription.canceled", "data": {"id": "sub_1"}})
    assert use(c, key, 1).status_code == 403


def test_7_plan_is_metered_and_failures_are_free(shop):
    c, out, _ = shop
    hook(c, bought())
    key = key_in(out)
    bad = c.post("/v1/office/mirror", files={"file": ("a.docx", docx_body(W + b"<w:p>"))}, headers={"X-Licence-Key": key})
    assert bad.status_code == 422
    assert [use(c, key, i).status_code for i in range(11)] == [200] * 10 + [402]


def test_7_pdf_plan_counts_pages(shop):
    c, out, st = shop
    hook(c, bought("pdf", "pack"))
    key = key_in(out)
    lid = licence.verify(PUB, key).lid
    r = c.post("/v1/pdf/remediate", files={"file": ("a.pdf", broken_visual_pdf())}, headers={"X-Licence-Key": key})
    assert r.status_code == 200
    st.charge(lid, [], 499, 500)
    r = c.post("/v1/pdf/remediate", files={"file": ("a.pdf", broken_visual_pdf())}, headers={"X-Licence-Key": key})
    assert r.status_code == 402 and r.json()["error"] == "plan_used_up"


def test_7_activation_device_limit(shop):
    c, _, _ = shop
    now = int(time.time())
    key = licence.issue(PRIV, {"lid": "L9", "eng": "receipt", "plan": "yearly", "sub": "s", "iat": now, "exp": now + 999})

    def act(i):
        return c.post("/v1/licence/activate", json={"key": key, "device": f"device-{i:012d}"}).status_code

    assert [act(i) for i in range(11)] == [200] * 10 + [403]
    assert act(3) == 200, "a known device can activate again"


def test_no_banned_word_leaks_in_errors(env):
    c, _, _ = env
    r = c.post("/v1/pdf/check", files={"file": ("a.pdf", b"%PDF-secret-words")})
    assert re.search("secret", r.text) is None


# ── 8. trial by new address and new device ──────────────────────────────────────────────────────────────────────
def test_8_new_address_and_device_do_not_give_endless_trials():
    out, st = OutboxMailer(), MemoryStore()
    c = TestClient(create_app(cfg(client_ip_header="x-real-ip"), st, out))
    done = []
    for n in range(8):
        h = {"X-Real-IP": "192.0.2.7"}
        ch = c.post("/v1/auth/start", json={"email": f"user{n}@example.com", "lang": "en"}, headers=h).json()["challenge"]
        s = c.post("/v1/auth/verify", json={"challenge": ch, "code": last_code(out), "device": f"dev-{n:020d}"}, headers=h).json()["session"]
        for i in range(3):
            f = {"file": ("a.docx", a_docx(f"\u0645\u0644\u0641 {n} {i}"))}
            done.append(c.post("/v1/office/mirror", files=f, headers={**h, "X-Session": s}).status_code)
    assert done.count(200) == 12 and done[-1] == 429
    other = {"X-Real-IP": "192.0.2.8", "X-Session": s}
    assert c.post("/v1/office/mirror", files={"file": ("a.docx", a_docx("\u0628"))}, headers=other).status_code == 200


# ── 9. free launch of one engine ────────────────────────────────────────────────────────────────────────────────
def test_9_only_the_launched_engine_answers():
    c = TestClient(create_app(cfg(engines=("office",)), MemoryStore(), OutboxMailer()))
    for path in ("/v1/pdf/check", "/v1/pdf/remediate", "/v1/pii/mask", "/v1/pii/unmask", "/v1/receipt/render"):
        assert c.post(path).status_code == 404, path
    assert c.post("/v1/office/mirror", files={"file": ("a", b"x")}).status_code == 401


def test_9_free_site_sells_nothing(tmp_path):
    assert json.loads((ROOT / "sites" / "config.json").read_text())["selling"] is False
    subprocess.run([sys.executable, str(ROOT / "tools" / "build_sites.py")], check=True, capture_output=True,
                   env={**os.environ, "SITES_OUT": str(tmp_path)})
    for page in (tmp_path / "office").rglob("*.html"):
        t = page.read_text()
        assert not re.search(r"(?i)USD|paddle(?!\.com)", t), page
    en = (tmp_path / "office" / "en" / "index.html").read_text()
    assert "waking up" in en and "3 files" in en


def test_4_damaged_file_is_named_as_such(env):
    c, out, _ = env
    path, make = BOMBS["broken_xml"]
    r = c.post(path, files={"file": ("a.docx", make())}, headers={"X-Session": session(c, out)})
    assert (r.status_code, r.json()["error"]) == (422, "unreadable_file")
