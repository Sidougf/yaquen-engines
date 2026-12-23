"""Request logs that can never contain a document: one JSON line, seven fixed keys, nothing from the request body,
headers, query string, file names or client address."""

from __future__ import annotations

import json
import logging
import secrets
import time

from starlette.types import ASGIApp, Message, Receive, Scope, Send

LOG = logging.getLogger("yq.request")
KEYS = ("ts", "method", "path", "status", "ms", "bytes_in", "req_id")
_KNOWN_PREFIXES = ("/v1/", "/health")


def _safe_path(path: str) -> str:
    # Only our own route shapes are logged; anything else becomes "other" (a path can carry user text).
    if path == "/health" or (path.startswith(_KNOWN_PREFIXES) and len(path) < 64 and path.isascii()):
        return path if all(c.isalnum() or c in "/-_" for c in path) else "other"
    return "other"


class RequestLog:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        start = time.perf_counter()
        req_id = secrets.token_hex(6)
        state = {"status": 0, "bytes_in": 0}

        async def recv() -> Message:
            msg = await receive()
            if msg["type"] == "http.request":
                state["bytes_in"] += len(msg.get("body", b""))
            return msg

        async def snd(msg: Message) -> None:
            if msg["type"] == "http.response.start":
                state["status"] = msg["status"]
                headers = list(msg.get("headers", []))
                headers.append((b"x-request-id", req_id.encode()))
                msg = {**msg, "headers": headers}
            await send(msg)

        try:
            await self.app(scope, recv, snd)
        finally:
            LOG.info(
                json.dumps(
                    {
                        "ts": round(time.time(), 3),
                        "method": scope.get("method", ""),
                        "path": _safe_path(scope.get("path", "")),
                        "status": state["status"],
                        "ms": round((time.perf_counter() - start) * 1000, 1),
                        "bytes_in": state["bytes_in"],
                        "req_id": req_id,
                    },
                    separators=(",", ":"),
                ),
            )


def setup() -> None:
    """Our logger prints only the JSON line; uvicorn's access log is off (it would print query strings)."""
    h = logging.StreamHandler()
    h.setFormatter(logging.Formatter("%(message)s"))
    LOG.handlers = [h]
    LOG.setLevel(logging.INFO)
    LOG.propagate = False
    logging.getLogger("uvicorn.access").disabled = True
