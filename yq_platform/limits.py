"""Request limits: body size per route (counted on the bytes received, not only the declared length), and per-address
counters kept in this process. Limits that must survive a restart (codes, mails, trials, plans) live in the store."""

from __future__ import annotations

import ipaddress
import json
import threading
import time
from collections.abc import Callable

from fastapi import HTTPException, UploadFile
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

CHUNK = 64 * 1024
FORM_OVERHEAD = 64 * 1024  # multipart envelope on top of the file itself
SMALL_BODY = 16 * 1024
WEBHOOK_BODY = 256 * 1024
_SMALL_PREFIXES = ("/v1/auth/", "/v1/licence/", "/v1/trial/")


async def read_capped(upload: UploadFile, max_bytes: int) -> bytes:
    buf = bytearray()
    while True:
        chunk = await upload.read(CHUNK)
        if not chunk:
            break
        buf += chunk
        if len(buf) > max_bytes:
            raise HTTPException(status_code=413, detail={"error": "too_large", "max_bytes": max_bytes})
    return bytes(buf)


def body_cap(path: str, max_upload: int) -> int:
    if path.startswith(_SMALL_PREFIXES):
        return SMALL_BODY
    if path.startswith("/v1/billing/"):
        return WEBHOOK_BODY
    return max_upload + FORM_OVERHEAD


class _TooLarge(HTTPException):
    def __init__(self, cap: int) -> None:
        super().__init__(413, {"error": "too_large", "max_bytes": cap})


class BodyCap:
    """Applies to every route, webhook included, and to bodies sent without a Content-Length."""

    def __init__(self, app: ASGIApp, max_upload: int) -> None:
        self.app = app
        self.max_upload = max_upload

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        cap = body_cap(scope.get("path", ""), self.max_upload)
        declared = next((v for k, v in scope["headers"] if k == b"content-length"), b"")
        if declared.isdigit() and int(declared) > cap:
            await _refuse(send, cap)
            return
        seen = 0

        async def recv() -> Message:
            nonlocal seen
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > cap:
                    raise _TooLarge(cap)
            return msg

        await self.app(scope, recv, send)


async def _refuse(send: Send, cap: int) -> None:
    body = json.dumps({"error": "too_large", "max_bytes": cap}).encode()
    await send({"type": "http.response.start", "status": 413, "headers": [
        (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), (b"cache-control", b"no-store")]})
    await send({"type": "http.response.body", "body": body})


class LocalLimiter:
    """Fixed-window counters in memory, with a bounded number of keys."""

    MAX_KEYS = 20_000

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._lock = threading.Lock()
        self._clock = clock
        self._rows: dict[str, tuple[float, int]] = {}  # key -> (window end, count)

    def _count(self, key: str, now: float) -> tuple[float, int]:
        end, n = self._rows.get(key, (0.0, 0))
        return (end, n) if end > now else (0.0, 0)

    def full(self, key: str, max_: int) -> int:
        """Seconds to wait when the key has reached its limit, else 0. Counts nothing."""
        now = self._clock()
        with self._lock:
            end, n = self._count(key, now)
            return max(1, int(end - now)) if n >= max_ else 0

    def hit(self, key: str, max_: int, per: int) -> int:
        """Count one event. Returns 0 when allowed, else the seconds to wait."""
        now = self._clock()
        with self._lock:
            end, n = self._count(key, now)
            if n >= max_:
                return max(1, int(end - now))
            if key not in self._rows and len(self._rows) >= self.MAX_KEYS:
                self._rows = {k: v for k, v in self._rows.items() if v[0] > now}
                while len(self._rows) >= self.MAX_KEYS:
                    self._rows.pop(next(iter(self._rows)))
            self._rows[key] = (end or now + per, n + 1)
            return 0


def client_ip(request: Request, header: str) -> str:
    """The caller's address. ``header`` names the one header the host itself writes (CLIENT_IP_HEADER): a header the
    caller could forge must never be used. In a list, the last entry is the one our own proxy added."""
    raw = ""
    if header:
        raw = request.headers.get(header, "").split(",")[-1].strip()
    if not raw:
        raw = request.client.host if request.client else ""
    try:
        ip = ipaddress.ip_address(raw)
    except ValueError:
        return "unknown"
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            return str(ip.ipv4_mapped)
        return str(ipaddress.ip_network((ip, 64), strict=False).network_address)  # one customer usually holds a /64
    return str(ip)
