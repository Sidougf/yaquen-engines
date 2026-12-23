"""Masking with reversible tokens.

mask(text) replaces each finding with a token such as [EMAIL_1]; the same value always gets the same token inside one
call. The token map ("vault") is returned sealed with AES-256-GCM: only this service (or the customer's on-premise
copy, with its own key) can open it, and it is never stored or logged. unmask(text, vault) puts the values back.
"""

from __future__ import annotations

import base64
import json
import os
import re
from dataclasses import dataclass, field

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .detectors import Finding, detect

TOKEN = re.compile(r"\[(EMAIL|IBAN|PASSPORT_MRZ|CARD|NATIONAL_ID|PASSPORT|PHONE|ACCOUNT|BIRTH_DATE|PERSON|ADDRESS)_(\d{1,7})\]")


class VaultError(ValueError):
    pass


def token_kind(token: str) -> str:
    return token[1:].rsplit("_", 1)[0]


@dataclass
class Masked:
    text: str
    mapping: dict[str, str] = field(default_factory=dict)  # token -> original value
    findings: list[Finding] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for f in self.findings:
            out[f.kind] = out.get(f.kind, 0) + 1
        return out


def mask(text: str, kinds: set[str] | None = None, mapping: dict[str, str] | None = None) -> Masked:
    """``mapping`` lets several texts (a conversation) share tokens."""
    mapping = dict(mapping or {})
    by_value = {(token_kind(k), v): k for k, v in mapping.items()}
    counters: dict[str, int] = {}
    # Numbers already taken: by the shared map, and by anything in the text that looks like a token already.
    for source in (" ".join(mapping), text):
        for m in TOKEN.finditer(source):
            counters[m.group(1)] = max(counters.get(m.group(1), 0), int(m.group(2)))
    findings = detect(text, kinds)
    out: list[str] = []
    pos = 0
    for f in findings:
        out.append(text[pos : f.start])
        key = (f.kind, f.value)
        found = by_value.get(key)
        if found is not None:
            tok = found
        else:
            counters[f.kind] = counters.get(f.kind, 0) + 1
            tok = f"[{f.kind}_{counters[f.kind]}]"
            by_value[key] = tok
            mapping[tok] = f.value
        out.append(tok)
        pos = f.end
    out.append(text[pos:])
    return Masked("".join(out), mapping, findings)


def unmask(text: str, mapping: dict[str, str]) -> str:
    return TOKEN.sub(lambda m: mapping.get(m.group(0), m.group(0)), text)


def _key(secret: bytes, salt: bytes) -> bytes:
    return HKDF(algorithm=SHA256(), length=32, salt=salt, info=b"yq-pii-vault-v1").derive(secret)


def seal(secret: bytes, mapping: dict[str, str]) -> str:
    salt, nonce = os.urandom(16), os.urandom(12)
    ct = AESGCM(_key(secret, salt)).encrypt(nonce, json.dumps(mapping, ensure_ascii=False).encode(), b"v1")
    return "V1." + base64.urlsafe_b64encode(salt + nonce + ct).decode().rstrip("=")


def open_vault(secret: bytes, vault: str) -> dict[str, str]:
    if not vault.startswith("V1."):
        raise VaultError("malformed")
    try:
        raw = base64.urlsafe_b64decode(vault[3:].strip() + "=" * (-len(vault[3:].strip()) % 4))
    except ValueError:
        raise VaultError("malformed") from None
    salt, nonce, ct = raw[:16], raw[16:28], raw[28:]
    try:
        data = AESGCM(_key(secret, salt)).decrypt(nonce, ct, b"v1")
    except Exception:
        raise VaultError("cannot_open") from None
    out: dict[str, str] = json.loads(data)
    return out
