"""Paddle Billing webhooks (sandbox first). Docs: https://developer.paddle.com/webhooks/signature-verification

- transaction.completed: a licence is issued and emailed. The engine and plan come from the custom data of the PRICE
  ({"engine": ..., "plan": ...}, set by the seller in Paddle), never from the transaction's custom data, which the
  buyer's browser can change. Items without it (other products of the same account) are ignored.
- adjustment.created / adjustment.updated: an approved full refund or a chargeback revokes that transaction's licence.
- subscription.canceled: revokes the licences of that subscription (Paddle sends it when the cancellation takes effect).

An event is recorded only after its work succeeded, so a failed mail makes Paddle send the event again. Repeats are
harmless: the licence id and dates come from the transaction, and the mail carries an idempotency key.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import threading
import time
import urllib.request
from collections.abc import Callable
from datetime import datetime
from typing import Any

from . import licence, tokens
from .mail import Mailer
from .store import Store

PLANS: dict[str, int] = {  # plan -> licence length in days
    "monthly": 31,
    "yearly": 366,
    "yearly_business": 366,
    "pack": 366,
}
# What each plan sells (tools/build_sites.py shows the same numbers): files, pages or requests for the licence's life.
# 0 = not counted.
QUOTAS: dict[tuple[str, str], int] = {
    ("office", "pack"): 10,
    ("office", "monthly"): 100,
    ("pdf", "pack"): 500,
    ("pdf", "monthly"): 5000,
    ("pii", "monthly"): 20_000,
    ("pii", "yearly"): 0,  # on-premise copy
    ("receipt", "yearly"): 0,
    ("receipt", "yearly_business"): 0,
}
DEVICES: dict[str, int] = {"yearly": 10, "yearly_business": 1000}
DEFAULT_DEVICES = 3
MAX_SKEW_S = 300
_ID = re.compile(r"^[a-z]{2,8}_[A-Za-z0-9]{1,64}$")
_LOCK = threading.Lock()


class WebhookError(ValueError):
    pass


class RetryLater(RuntimeError):
    """Something outside failed (mail, Paddle API): answer 503 so that Paddle sends the event again."""


def quota(engine: str, plan: str, qty: int = 1) -> int | None:
    """Units a licence may use, 0 for unlimited, None when this plan does not exist for the engine."""
    q = QUOTAS.get((engine, plan))
    return None if q is None else q * max(1, qty)


def device_limit(plan: str, qty: int = 1) -> int:
    return DEVICES.get(plan, DEFAULT_DEVICES) * max(1, qty)


def verify_signature(secret: str, header: str, raw_body: bytes, now: float | None = None) -> None:
    parts = dict(p.split("=", 1) for p in header.split(";") if "=" in p)
    ts, h1 = parts.get("ts", ""), parts.get("h1", "")
    if not ts.isdigit() or not h1:
        raise WebhookError("malformed_signature")
    if abs((now or time.time()) - int(ts)) > MAX_SKEW_S:
        raise WebhookError("stale")
    want = hmac.new(secret.encode(), ts.encode() + b":" + raw_body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(want.encode(), h1.encode()):
        raise WebhookError("bad_signature")


def customer_email(api_base: str, api_key: str, customer_id: str) -> str:
    req = urllib.request.Request(
        f"{api_base}/customers/{customer_id}", headers={"Authorization": f"Bearer {api_key}"},
    )
    with urllib.request.urlopen(req, timeout=15) as r:  # noqa: S310
        data: dict[str, Any] = json.loads(r.read())
    return str(data["data"]["email"])


def transaction_ref(token_secret: bytes, transaction_id: str) -> str:
    return tokens.keyed_hash(token_secret, "transaction", transaction_id)


def revocation_keys(lic: licence.Licence) -> list[str]:
    """Any of these on the revocation list ends the licence: itself, its transaction, its subscription."""
    return [k for k in dict.fromkeys((lic.lid, lic.lid.split("-")[0], lic.ref)) if k]


def subscription_ref(token_secret: bytes, subscription_id: str) -> str:
    return tokens.keyed_hash(token_secret, "subscription", subscription_id)


def _id(value: Any) -> str:
    if not isinstance(value, str) or not _ID.match(value):
        raise WebhookError("bad_id")
    return value


def handle(
    event: dict[str, Any],
    store: Store,
    mailer: Mailer,
    signing_key: str,
    token_secret: bytes,
    email_lookup: Callable[[str], str],
) -> list[str]:
    """Returns the ids of the licences sent by this call."""
    event_id = _id(event.get("event_id"))
    kind = event.get("event_type")
    data = event.get("data") or {}
    with _LOCK:  # Paddle repeats an event that takes over 5 seconds: the repeat waits, then sees it is done
        if store.event_done(event_id):
            return []
        sent: list[str] = []
        if kind == "transaction.completed":
            sent = _completed(event, data, mailer, signing_key, token_secret, email_lookup)
        elif kind in ("adjustment.created", "adjustment.updated"):
            _adjusted(data, store, token_secret)
        elif kind == "subscription.canceled":
            store.revoke(subscription_ref(token_secret, _id(data.get("id"))), "subscription canceled")
        else:
            return []
        store.record_event(event_id)
        return sent


def _completed(
    event: dict[str, Any], data: dict[str, Any], mailer: Mailer, signing_key: str, token_secret: bytes,
    email_lookup: Callable[[str], str],
) -> list[str]:
    ours = []
    for line, item in enumerate(data.get("items") or []):
        custom = (item.get("price") or {}).get("custom_data") or {}
        if "engine" not in custom:
            continue
        if quota(str(custom["engine"]), str(custom.get("plan"))) is None:
            raise WebhookError("bad_price_custom_data")
        ours.append((line, str(custom["engine"]), str(custom["plan"]), int(item.get("quantity") or 1)))
    if not ours:
        return []
    txn = _id(data.get("id"))
    try:
        issued = int(datetime.fromisoformat(str(event.get("occurred_at"))).timestamp())
    except ValueError:
        raise WebhookError("bad_date") from None
    sub_id = data.get("subscription_id")
    try:
        email = email_lookup(_id(data.get("customer_id")))
    except (OSError, ValueError, KeyError) as e:
        if isinstance(e, WebhookError):
            raise
        raise RetryLater("customer_lookup") from None
    lids, keys = [], []
    for line, engine, plan, qty in ours:
        lid = f"{transaction_ref(token_secret, txn)}-{line}"
        payload = {"lid": lid, "eng": engine, "plan": plan, "qty": qty, "iat": issued, "exp": issued + PLANS[plan] * 86400,
                   "sub": tokens.keyed_hash(token_secret, "email", email.strip().lower())}
        if sub_id:
            payload["ref"] = subscription_ref(token_secret, _id(sub_id))
        lids.append(lid)
        keys.append(licence.issue(signing_key, payload))
    text = "\n\n".join(keys)
    try:
        mailer.send(
            email,
            "Yaquen licence key / مفتاح الترخيص",
            f"Your licence key:\n{text}\n\nمفتاح الترخيص هو السطر أعلاه.\n\nKeep it private. Help: reply to this email.",
            idem=f"licence-{txn}",
        )
    except (OSError, RuntimeError):
        raise RetryLater("mail") from None
    return lids


def _adjusted(data: dict[str, Any], store: Store, token_secret: bytes) -> None:
    if data.get("status") != "approved" or data.get("action") not in ("refund", "chargeback"):
        return
    # A partial refund is a goodwill gesture: the licence stays. A chargeback always revokes.
    if data["action"] == "refund" and data.get("type") != "full":
        return
    txn = _id(data.get("transaction_id"))
    store.revoke(transaction_ref(token_secret, txn), str(data["action"]))
