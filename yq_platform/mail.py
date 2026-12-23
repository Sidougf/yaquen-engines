"""Transactional email through Resend's HTTP API (POST https://api.resend.com/emails)."""

from __future__ import annotations

import json
import urllib.request
from typing import Protocol

from . import __version__


class Mailer(Protocol):
    def send(self, to: str, subject: str, text: str, idem: str = "") -> None: ...


class ResendMailer:
    URL = "https://api.resend.com/emails"

    def __init__(self, api_key: str, sender: str) -> None:
        self.api_key = api_key
        self.sender = sender

    def send(self, to: str, subject: str, text: str, idem: str = "") -> None:
        """``idem``: the same key within 24 hours never sends a second mail."""
        body = json.dumps({"from": f"Yaquen <{self.sender}>", "to": [to], "subject": subject, "text": text}).encode()
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json",
                   "Accept": "application/json", "User-Agent": f"yaquen-engines/{__version__}"}
        if idem:
            headers["Idempotency-Key"] = idem
        req = urllib.request.Request(self.URL, data=body, method="POST", headers=headers)
        with urllib.request.urlopen(req, timeout=15) as r:  # noqa: S310
            if r.status >= 300:
                raise RuntimeError("mail_failed")


class OutboxMailer:
    """Test and dev mailer: keeps messages in memory."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    def send(self, to: str, subject: str, text: str, idem: str = "") -> None:
        self.sent.append((to, subject, text))
