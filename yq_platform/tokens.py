"""Small signed tokens (HMAC-SHA256) for stateless steps: email challenges, sessions, give-back tickets."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any


class TokenError(ValueError):
    pass


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def keyed_hash(secret: bytes, purpose: str, value: str) -> str:
    """Stable pseudonym of a value (email, device, IP): the only form we store."""
    return hmac.new(secret, f"{purpose}:{value}".encode(), hashlib.sha256).hexdigest()[:32]


def sign(secret: bytes, kind: str, payload: dict[str, Any], ttl_s: int, now: float | None = None) -> str:
    body = {**payload, "k": kind, "exp": int((now or time.time()) + ttl_s)}
    raw = _b64(json.dumps(body, separators=(",", ":"), sort_keys=True).encode())
    mac = _b64(hmac.new(secret, raw.encode(), hashlib.sha256).digest())
    return f"{raw}.{mac}"


def verify(secret: bytes, kind: str, token: str, now: float | None = None) -> dict[str, Any]:
    try:
        raw, mac = token.split(".")
    except ValueError:
        raise TokenError("malformed") from None
    good = _b64(hmac.new(secret, raw.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(good.encode(), mac.encode()):
        raise TokenError("bad_signature")
    body: dict[str, Any] = json.loads(_unb64(raw))
    if body.get("k") != kind:
        raise TokenError("wrong_kind")
    if int(body.get("exp", 0)) < (now or time.time()):
        raise TokenError("expired")
    return body
