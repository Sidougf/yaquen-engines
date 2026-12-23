import base64
import io
import json
import logging
import time

import docx
import pytest
from fastapi.testclient import TestClient
from pdf_fixtures import broken_visual_pdf

from api.main import create_app
from yq_platform import licence
from yq_platform.config import Config
from yq_platform.mail import OutboxMailer
from yq_platform.store import MemoryStore

PRIV, PUB = licence.new_keypair()
SECRET_TEXT = "سرّي-جدا-4111111111111111"
DEVICE = "dev-0123456789abcdef"


def cfg(**kw):
    base = dict(env="test", max_upload_bytes=10 * 1024 * 1024, allowed_origins=("https://pdf.example.com",),
                token_secret=b"t" * 40, licence_public_key=PUB, licence_signing_key=PRIV, gas_url="", gas_secret="",
                resend_api_key="", sender_email="", paddle_webhook_secret="whsec", paddle_api_key="",
                paddle_api_base="https://sandbox-api.paddle.com", pii_upstream_url="")
    base.update(kw)
    return Config(**base)


@pytest.fixture()
def env():
    out = OutboxMailer()
    app = create_app(cfg(), MemoryStore(), out)
    return TestClient(app), out


def session(client, out):
    ch = client.post("/v1/auth/start", json={"email": "user@example.com", "lang": "fr"}).json()["challenge"]
    code = next(w for w in out.sent[-1][2].split() if w.isdigit() and len(w) == 6)
    return client.post("/v1/auth/verify", json={"challenge": ch, "code": code, "device": DEVICE}).json()["session"]


def key(engine="*"):
    now = int(time.time())
    return licence.issue(PRIV, {"lid": "L" + engine.strip("*") + "x", "eng": engine, "plan": "monthly", "sub": "s",
                                "iat": now, "exp": now + 3600})


def a_docx(text="مرحبا بكم"):
    d = docx.Document()
    d.add_paragraph(text)
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def report(r):
    return json.loads(base64.urlsafe_b64decode(r.headers["X-Yq-Report"]))


def test_health(env):
    c, _ = env
    assert c.get("/health").json()["ok"] is True


def test_needs_session_or_licence(env):
    c, _ = env
    r = c.post("/v1/office/mirror", files={"file": ("a.docx", a_docx())})
    assert r.status_code == 401 and r.json()["error"] == "session_or_licence_required"


def test_office_trial_counts_and_ends(env):
    c, out = env
    s = session(c, out)
    for i in range(3):
        r = c.post("/v1/office/mirror", files={"file": ("a.docx", a_docx(f"نص {i}"))}, headers={"X-Session": s})
        assert r.status_code == 200, r.text
        assert report(r)["access"]["used"] == i + 1
    r = c.post("/v1/office/mirror", files={"file": ("a.docx", a_docx("آخر"))}, headers={"X-Session": s})
    assert r.status_code == 402 and r.json()["error"] == "trial_over"


def test_licence_access_and_wrong_engine(env):
    c, _ = env
    r = c.post("/v1/office/mirror", files={"file": ("a.docx", a_docx())}, headers={"X-Licence-Key": key("office")})
    assert r.status_code == 200 and report(r)["access"]["mode"] == "licence"
    r = c.post("/v1/pii/mask", json={"text": "a@b.dz"}, headers={"X-Licence-Key": key("office")})
    assert r.status_code == 403


def test_upload_cap(env):
    c, _ = env
    app = create_app(cfg(max_upload_bytes=1000), MemoryStore(), OutboxMailer())
    c = TestClient(app)
    r = c.post("/v1/office/mirror", files={"file": ("a.docx", b"x" * 5000)}, headers={"X-Licence-Key": key()})
    assert r.status_code == 413


def test_pii_mask_unmask(env):
    c, _ = env
    r = c.post("/v1/pii/mask", json={"text": "mail a@b.dz"}, headers={"X-Licence-Key": key("pii")}).json()
    assert r["text"] == "mail [EMAIL_1]" and "a@b" not in r["vault"]
    back = c.post("/v1/pii/unmask", json={"text": "re [EMAIL_1]", "vault": r["vault"]}).json()
    assert back["text"] == "re a@b.dz"


def test_pdf_remediate_and_exports(env):
    c, _ = env
    for output, mt in (("pdf", "application/pdf"), ("epub", "application/epub+zip")):
        r = c.post("/v1/pdf/remediate", files={"file": ("a.pdf", broken_visual_pdf())},
                   data={"output": output, "alt": json.dumps({"1:1": "شعار"})}, headers={"X-Licence-Key": key()})
        assert r.status_code == 200, r.text
        assert r.headers["content-type"].startswith(mt)
    chk = c.post("/v1/pdf/check", files={"file": ("a.pdf", broken_visual_pdf())}).json()
    assert "tagged" in chk["failed"]


def test_receipt_trial_mark_and_formats(env):
    c, out = env
    s = session(c, out)
    body = {"items": [{"type": "text", "text": "مرحبا"}, {"type": "pair", "label": "قهوة", "value": "12.00"}],
            "output": "png"}
    r = c.post("/v1/receipt/render", json=body, headers={"X-Session": s})
    assert r.status_code == 200 and r.content[:4] == b"\x89PNG"
    body["output"] = "escpos"
    body["zatca"] = {"seller": "متجر", "vat_number": "300000000000003", "timestamp": "2026-01-01T10:00:00Z",
                     "total": "115.00", "vat_total": "15.00"}
    r = c.post("/v1/receipt/render", json=body, headers={"X-Licence-Key": key("receipt")})
    assert r.status_code == 200 and r.content.startswith(b"\x1b@")


def test_activation_binds_device(env):
    c, _ = env
    r = c.post("/v1/licence/activate", json={"key": key("receipt"), "device": DEVICE}).json()
    lic = licence.verify(PUB, r["token"], device=r["device"])
    assert lic.covers("receipt")


def test_paddle_webhook_rejects_bad_signature(env):
    c, _ = env
    r = c.post("/v1/billing/paddle-webhook", content=b"{}", headers={"Paddle-Signature": "ts=1;h1=00"})
    assert r.status_code == 400


def test_no_document_body_in_logs(env, caplog):
    c, out = env
    caplog.set_level(logging.DEBUG)
    s = session(c, out)
    c.post("/v1/office/mirror", files={"file": ("a.docx", a_docx(SECRET_TEXT))}, headers={"X-Session": s})
    c.post("/v1/pii/mask", json={"text": SECRET_TEXT}, headers={"X-Session": s})
    c.post("/v1/receipt/render", json={"items": [{"type": "text", "text": SECRET_TEXT}]}, headers={"X-Session": s})
    c.post("/v1/pdf/remediate", files={"file": ("a.pdf", b"%PDF-" + SECRET_TEXT.encode())}, headers={"X-Session": s})
    logs = "\n".join(r.getMessage() for r in caplog.records)
    assert logs, "request log lines expected"
    for needle in (SECRET_TEXT, "4111111111111111", "user@example.com"):
        assert needle not in logs


def test_pdf_trial_page_limit(env):
    import pikepdf

    c, out = env
    s = session(c, out)
    pdf = pikepdf.new()
    for _ in range(31):
        pdf.add_blank_page()
    b = io.BytesIO()
    pdf.save(b)
    r = c.post("/v1/pdf/remediate", files={"file": ("a.pdf", b.getvalue())}, headers={"X-Session": s})
    assert r.status_code == 413 and r.json()["error"] == "trial_too_many_pages"
