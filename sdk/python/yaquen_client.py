"""Yaquen engines client for Python 3.10+. Standard library only; offline licence check needs `cryptography`."""

from __future__ import annotations

import base64
import json
import time
import urllib.error
import urllib.request
import uuid
from typing import Any


class YaquenError(Exception):
    def __init__(self, status: int, code: str) -> None:
        super().__init__(f"{status} {code}")
        self.status, self.code = status, code


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def verify_licence(token: str, public_key_b64: str, device: str | None = None, now: float | None = None) -> dict[str, Any]:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    parts = token.strip().split(".")
    if len(parts) != 3 or parts[0] != "YQ1":
        raise YaquenError(0, "licence_malformed")
    try:
        Ed25519PublicKey.from_public_bytes(_unb64(public_key_b64)).verify(_unb64(parts[2]), f"YQ1.{parts[1]}".encode())
    except (InvalidSignature, ValueError):
        raise YaquenError(0, "licence_bad_signature") from None
    p: dict[str, Any] = json.loads(_unb64(parts[1]))
    if (now or time.time()) >= int(p["exp"]):
        raise YaquenError(0, "licence_expired")
    if p.get("dev") and device is not None and p["dev"] != device:
        raise YaquenError(0, "licence_other_device")
    return p


class Client:
    def __init__(self, base_url: str, licence_key: str | None = None, session: str | None = None, timeout: float = 120) -> None:
        if not base_url.startswith("https://") and not base_url.startswith("http://127.0.0.1"):
            raise ValueError("base_url must be https")
        self.base_url, self.licence_key, self.session, self.timeout = base_url.rstrip("/"), licence_key, session, timeout

    def wake(self, tries: int = 20, delay: float = 3.0) -> bool:
        """Free hosting sleeps after 15 idle minutes; the first call can take up to about a minute."""
        for _ in range(tries):
            try:
                with urllib.request.urlopen(self.base_url + "/health", timeout=10):  # noqa: S310
                    return True
            except (urllib.error.URLError, TimeoutError):
                time.sleep(delay)
        return False

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        h = dict(extra or {})
        if self.licence_key:
            h["X-Licence-Key"] = self.licence_key
        elif self.session:
            h["X-Session"] = self.session
        return h

    def _post(self, path: str, body: bytes, ctype: str) -> tuple[bytes, dict[str, Any] | None]:
        req = urllib.request.Request(self.base_url + path, data=body, method="POST", headers=self._headers({"Content-Type": ctype}))
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:  # noqa: S310
                rep = r.headers.get("X-Yq-Report")
                return r.read(), (json.loads(_unb64(rep)) if rep else None)
        except urllib.error.HTTPError as e:
            try:
                code = json.loads(e.read()).get("error", f"http_{e.code}")
            except ValueError:
                code = f"http_{e.code}"
            raise YaquenError(e.code, code) from None

    def _json(self, path: str, payload: dict[str, Any]) -> Any:
        data, _ = self._post(path, json.dumps(payload).encode(), "application/json")
        return json.loads(data)

    def _file(self, path: str, data: bytes, name: str, fields: dict[str, str] | None = None) -> tuple[bytes, dict[str, Any] | None]:
        b = uuid.uuid4().hex
        parts = [f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in (fields or {}).items()]
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                     "Content-Type: application/octet-stream\r\n\r\n".encode() + data + b"\r\n")
        return self._post(path, b"".join(parts) + f"--{b}--\r\n".encode(), f"multipart/form-data; boundary={b}")

    def start_trial(self, email: str, lang: str = "en") -> str:
        return str(self._json("/v1/auth/start", {"email": email, "lang": lang})["challenge"])

    def verify_code(self, challenge: str, code: str, device: str) -> str:
        self.session = str(self._json("/v1/auth/verify", {"challenge": challenge, "code": code, "device": device})["session"])
        return self.session

    def mirror_office(self, data: bytes, scope: str = "auto", lang: str = "ar-SA") -> tuple[bytes, dict[str, Any] | None]:
        return self._file("/v1/office/mirror", data, "document", {"scope": scope, "lang": lang})

    def remediate_pdf(self, data: bytes, output: str = "pdf", title: str = "", alt: dict[str, str] | None = None) -> tuple[bytes, dict[str, Any] | None]:
        return self._file("/v1/pdf/remediate", data, "document.pdf", {"output": output, "title": title, "alt": json.dumps(alt or {})})

    def mask_text(self, text: str) -> dict[str, Any]:
        out: dict[str, Any] = self._json("/v1/pii/mask", {"text": text})
        return out

    def unmask_text(self, text: str, vault: str) -> str:
        return str(self._json("/v1/pii/unmask", {"text": text, "vault": vault})["text"])

    def render_receipt(self, receipt: dict[str, Any]) -> bytes:
        data, _ = self._post("/v1/receipt/render", json.dumps(receipt).encode(), "application/json")
        return data
