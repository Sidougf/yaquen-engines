"""Paddle Billing webhooks (sandbox first). Docs: https://developer.paddle.com/webhooks/signature-verification

On ``transaction.completed`` a licence key is issued for the engine and plan carried in the transaction's custom_data
({"engine": ..., "plan": ...}), and sent by email. Each event id is handled once (store.seen_event).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
import urllib.request
from typing import Any

from . import licence, tokens
from .mail import Mailer
from .store import Store

PLANS: dict[str, int] = {  # plan -> licence length in days
    "monthly": 31,
    "yearly": 366,
    "pack": 366,
}
MAX_SKEW_S = 300


class WebhookError(ValueError):
    pass


def verify_signature(secret: str, header: str, raw_body: bytes, now: float | None = None) -> None:
    parts = dict(p.split("=", 1) for p in header.split(";") if "=" in p)
    ts, h1 = parts.get("ts", ""), parts.get("h1", "")
    if not ts.isdigit() or not h1:
        raise WebhookError("malformed_signature")
    if abs((now or time.time()) - int(ts)) > MAX_SKEW_S:
        raise WebhookError("stale")
    want = hmac.new(secret.encode(), ts.encode() + b":" + raw_body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(want, h1):
        raise WebhookError("bad_signature")


def customer_email(api_base: str, api_key: str, customer_id: str) -> str:
    req = urllib.request.Request(
        f"{api_base}/customers/{customer_id}", headers={"Authorization": f"Bearer {api_key}"},
    )
    with urllib.request.urlopen(req, timeout=15) as r:  # noqa: S310
        data: dict[str, Any] = json.loads(r.read())
    return str(data["data"]["email"])


def handle(
    event: dict[str, Any],
    store: Store,
    mailer: Mailer,
    signing_key: str,
    token_secret: bytes,
    email_lookup: Any,
) -> str | None:
    """Returns the issued licence id, or None when the event needs nothing."""
    if store.seen_event(str(event.get("event_id", ""))):
        return None
    if event.get("event_type") != "transaction.completed":
        return None
    data = event.get("data", {})
    custom = data.get("custom_data") or {}
    engine = custom.get("engine")
    plan = custom.get("plan")
    if engine not in licence.ENGINES or plan not in PLANS:
        raise WebhookError("bad_custom_data")
    email = email_lookup(str(data.get("customer_id", "")))
    now = int(time.time())
    lid = secrets.token_hex(8)
    key = licence.issue(
        signing_key,
        {"lid": lid, "eng": engine, "plan": plan, "sub": tokens.keyed_hash(token_secret, "email", email.lower()),
         "iat": now, "exp": now + PLANS[plan] * 86400},
    )
    mailer.send(
        email,
        "Yaquen licence key / مفتاح الترخيص",
        f"Your licence key:\n{key}\n\nمفتاح الترخيص:\n{key}\n\nKeep it private. Help: reply to this email.",
    )
    return lid
