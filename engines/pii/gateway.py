"""Gateway mode: mask a chat request before it reaches an AI provider, unmask the answer on the way back.

Accepts the common chat format {"messages": [{"role": ..., "content": "..."}], ...}. Every string content is masked
with one shared token map; the provider sees only tokens. The reply's text fields are unmasked before returning.
"""

from __future__ import annotations

import json
import urllib.request
from collections.abc import Callable
from typing import Any

from .shield import mask, unmask

Sender = Callable[[str, bytes, dict[str, str]], bytes]


def http_sender(url: str, body: bytes, headers: dict[str, str]) -> bytes:
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=120) as r:  # noqa: S310 (upstream URL set by the operator)
        out: bytes = r.read()
        return out


def _walk_strings(obj: Any, fn: Callable[[str], str]) -> Any:
    if isinstance(obj, str):
        return fn(obj)
    if isinstance(obj, list):
        return [_walk_strings(x, fn) for x in obj]
    if isinstance(obj, dict):
        return {k: _walk_strings(v, fn) if k in ("content", "text", "messages", "choices", "message", "parts") or
                isinstance(v, (list, dict)) else v for k, v in obj.items()}
    return obj


def forward(payload: dict[str, Any], upstream: str, auth: str | None, send: Sender = http_sender) -> tuple[dict[str, Any], dict[str, int]]:
    mapping: dict[str, str] = {}
    counts: dict[str, int] = {}

    def m(s: str) -> str:
        r = mask(s, None, mapping)
        mapping.update(r.mapping)
        for k, v in r.counts().items():
            counts[k] = counts.get(k, 0) + v
        return r.text

    messages = payload.get("messages")
    if not isinstance(messages, list):
        raise ValueError("messages_required")
    safe = dict(payload)
    safe["messages"] = [
        {**msg, "content": _walk_strings(msg.get("content"), m)} if isinstance(msg, dict) else msg for msg in messages
    ]
    headers = {"Content-Type": "application/json"}
    if auth:
        headers["Authorization"] = auth
    raw = send(upstream, json.dumps(safe, ensure_ascii=False).encode(), headers)
    reply = json.loads(raw)
    return _walk_strings(reply, lambda s: unmask(s, mapping)), counts
