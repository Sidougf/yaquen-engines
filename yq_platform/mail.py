"""Transactional email through Brevo's HTTP API (https://developers.brevo.com/reference/sendtransacemail)."""

from __future__ import annotations

import json
import urllib.request
from typing import Protocol


class Mailer(Protocol):
    def send(self, to: str, subject: str, text: str) -> None: ...


class BrevoMailer:
    URL = "https://api.brevo.com/v3/smtp/email"

    def __init__(self, api_key: str, sender: str) -> None:
        self.api_key = api_key
        self.sender = sender

    def send(self, to: str, subject: str, text: str) -> None:
        body = json.dumps(
            {"sender": {"email": self.sender, "name": "Yaquen"}, "to": [{"email": to}], "subject": subject,
             "textContent": text},
        ).encode()
        req = urllib.request.Request(
            self.URL, data=body, method="POST",
            headers={"api-key": self.api_key, "Content-Type": "application/json", "Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=15) as r:  # noqa: S310
            if r.status >= 300:
                raise RuntimeError("mail_failed")


class OutboxMailer:
    """Test and dev mailer: keeps messages in memory."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    def send(self, to: str, subject: str, text: str) -> None:
        self.sent.append((to, subject, text))
