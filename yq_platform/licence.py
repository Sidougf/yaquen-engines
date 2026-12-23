"""Licences are Ed25519-signed tokens that every SDK and the API verify offline with the public key.

Format: YQ1.<base64url JSON payload>.<base64url signature>
Payload: {"lid": licence id, "eng": engine or "*", "plan": plan, "sub": keyed email hash, "iat": issued, "exp": expiry,
          "qty": quantity bought, "ref": optional keyed subscription id (revokes every licence of that subscription),
          "dev": optional device hash for offline SDK activation}
The private key lives only in the LICENCE_SIGNING_KEY environment variable of the service. Revocation is a list the
service checks online; an offline SDK keeps working until the licence expires.
"""

from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat

PREFIX = "YQ1"
ENGINES = ("pdf", "receipt", "office", "pii", "*")


class LicenceError(ValueError):
    pass


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def new_keypair() -> tuple[str, str]:
    """Returns (private, public) as base64url raw 32-byte keys. Run tools/make_licence_keys.py, never commit output."""
    k = Ed25519PrivateKey.generate()
    priv = k.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    pub = k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return _b64(priv), _b64(pub)


def keypair_from_seed(seed: str) -> tuple[str, str]:
    """Deterministic key pair from a long random secret (Render "Generate" value): the owner never handles raw keys.
    Changing the seed invalidates every licence issued with the old one."""
    from cryptography.hazmat.primitives.hashes import SHA256
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    if len(seed) < 32:
        raise LicenceError("seed_too_short")
    raw = HKDF(algorithm=SHA256(), length=32, salt=b"yq-licence", info=b"ed25519-v1").derive(seed.encode())
    k = Ed25519PrivateKey.from_private_bytes(raw)
    pub = k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return _b64(raw), _b64(pub)


@dataclass(frozen=True)
class Licence:
    lid: str
    engine: str
    plan: str
    sub: str
    iat: int
    exp: int
    dev: str | None
    qty: int = 1
    ref: str = ""

    def covers(self, engine: str) -> bool:
        return self.engine in ("*", engine)


def issue(private_b64: str, payload: dict[str, Any]) -> str:
    if payload.get("eng") not in ENGINES:
        raise LicenceError("bad_engine")
    key = Ed25519PrivateKey.from_private_bytes(_unb64(private_b64))
    body = _b64(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    sig = key.sign(f"{PREFIX}.{body}".encode())
    return f"{PREFIX}.{body}.{_b64(sig)}"


def verify(public_b64: str, token: str, now: float | None = None, device: str | None = None) -> Licence:
    parts = token.strip().split(".")
    if len(parts) != 3 or parts[0] != PREFIX:
        raise LicenceError("malformed")
    try:
        pub = Ed25519PublicKey.from_public_bytes(_unb64(public_b64))
        pub.verify(_unb64(parts[2]), f"{PREFIX}.{parts[1]}".encode())
    except (InvalidSignature, ValueError):
        raise LicenceError("bad_signature") from None
    p = json.loads(_unb64(parts[1]))
    lic = Licence(p["lid"], p["eng"], p["plan"], p["sub"], int(p["iat"]), int(p["exp"]), p.get("dev"),
                  int(p.get("qty", 1)), str(p.get("ref", "")))
    if lic.exp < (now or time.time()):
        raise LicenceError("expired")
    if lic.dev and device is not None and lic.dev != device:
        raise LicenceError("other_device")
    return lic
