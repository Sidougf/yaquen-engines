import hashlib
import hmac
import json
import time

import pytest

from yq_platform import accounts, billing, licence, tokens
from yq_platform.mail import OutboxMailer
from yq_platform.store import MemoryStore, TrialOver

SECRET = b"x" * 40


def test_token_roundtrip_and_tamper():
    t = tokens.sign(SECRET, "k", {"a": 1}, 60)
    assert tokens.verify(SECRET, "k", t)["a"] == 1
    with pytest.raises(tokens.TokenError):
        tokens.verify(SECRET, "other", t)
    with pytest.raises(tokens.TokenError):
        tokens.verify(b"y" * 40, "k", t)
    with pytest.raises(tokens.TokenError):
        tokens.verify(SECRET, "k", t, now=time.time() + 120)


def test_licence_sign_verify_engine_and_device():
    priv, pub = licence.new_keypair()
    now = int(time.time())
    tok = licence.issue(priv, {"lid": "L1", "eng": "office", "plan": "monthly", "sub": "s", "iat": now, "exp": now + 99})
    lic = licence.verify(pub, tok)
    assert lic.covers("office") and not lic.covers("pdf")
    with pytest.raises(licence.LicenceError):
        licence.verify(pub, tok, now=now + 1000)
    _, other_pub = licence.new_keypair()
    with pytest.raises(licence.LicenceError):
        licence.verify(other_pub, tok)
    bound = licence.issue(priv, {"lid": "L1", "eng": "*", "plan": "yearly", "sub": "s", "iat": now, "exp": now + 99, "dev": "D"})
    assert licence.verify(pub, bound, device="D").covers("pii")
    with pytest.raises(licence.LicenceError):
        licence.verify(pub, bound, device="E")


def test_email_code_flow_session_has_no_email():
    out = OutboxMailer()
    ch = accounts.start(SECRET, out, "Owner@Example.com", "ar")
    code = next(w for w in out.sent[-1][2].split() if w.isdigit() and len(w) == 6)
    with pytest.raises(accounts.AuthError):
        accounts.finish(SECRET, ch, "000000" if code != "000000" else "111111", "dev-0123456789abcdef")
    s = accounts.finish(SECRET, ch, code, "dev-0123456789abcdef")
    assert "example" not in s.lower()
    sess = accounts.session(SECRET, s)
    assert sess.subject and sess.device


def test_trial_counting_same_doc_once_and_limit():
    st = MemoryStore()
    r1 = st.take("office", "s", "d", "doc1")
    r2 = st.take("office", "s", "d", "doc1")
    assert r1.used == 1 and r2.used == 1 and not r2.counted
    st.take("office", "s", "d", "doc2")
    st.take("office", "s", "d", "doc3")
    with pytest.raises(TrialOver):
        st.take("office", "s", "d", "doc4")
    # another email on the same device shares the device counter
    with pytest.raises(TrialOver):
        st.take("office", "s2", "d", "doc5")


def _paddle_header(secret, body, ts=None):
    ts = str(int(ts or time.time()))
    h = hmac.new(secret.encode(), f"{ts}:".encode() + body, hashlib.sha256).hexdigest()
    return f"ts={ts};h1={h}"


def test_paddle_signature():
    body = b'{"a":1}'
    billing.verify_signature("whsec", _paddle_header("whsec", body), body)
    with pytest.raises(billing.WebhookError):
        billing.verify_signature("whsec", _paddle_header("other", body), body)
    with pytest.raises(billing.WebhookError):
        billing.verify_signature("whsec", _paddle_header("whsec", body, time.time() - 3600), body)


def test_paddle_event_issues_licence_once():
    priv, pub = licence.new_keypair()
    st, out = MemoryStore(), OutboxMailer()
    ev = {"event_id": "evt_1", "event_type": "transaction.completed",
          "data": {"customer_id": "ctm_1", "custom_data": {"engine": "pdf", "plan": "monthly"}}}
    lid = billing.handle(ev, st, out, priv, SECRET, lambda _c: "buyer@example.com")
    assert lid and len(out.sent) == 1
    key = next(w for w in out.sent[0][2].split() if w.startswith("YQ1."))
    assert licence.verify(pub, key).covers("pdf")
    assert billing.handle(ev, st, out, priv, SECRET, lambda _c: "buyer@example.com") is None
    assert len(out.sent) == 1
    json.dumps(ev)


def test_licence_keys_from_seed(monkeypatch):
    from yq_platform.config import load

    monkeypatch.setenv("LICENCE_SEED", "q" * 40)
    monkeypatch.delenv("LICENCE_SIGNING_KEY", raising=False)
    c1, c2 = load(), load()
    assert c1.licence_signing_key == c2.licence_signing_key and c1.licence_public_key
    now = int(time.time())
    tok = licence.issue(c1.licence_signing_key, {"lid": "L", "eng": "*", "plan": "pack", "sub": "s", "iat": now, "exp": now + 9})
    assert licence.verify(c1.licence_public_key, tok).covers("pdf")
    monkeypatch.setenv("LICENCE_SEED", "short")
    with pytest.raises(Exception):
        load()
