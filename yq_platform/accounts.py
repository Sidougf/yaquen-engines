"""Accounts by email code, without a database: a signed challenge holds the code's hash; a signed session holds the
keyed hashes of the email and the device. The email address itself is never stored or logged."""

from __future__ import annotations

import hmac
import re
import secrets
from dataclasses import dataclass

from . import tokens
from .mail import Mailer

EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,24}$")
DEVICE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")

TEXTS = {
    "ar": ("رمز التحقق", "رمز التحقق الخاص بك: {code}\nصالح لمدة 15 دقيقة."),
    "fr": ("Code de vérification", "Votre code : {code}\nValable 15 minutes."),
    "en": ("Verification code", "Your code: {code}\nValid for 15 minutes."),
}


class AuthError(ValueError):
    pass


@dataclass(frozen=True)
class Session:
    subject: str  # keyed hash of the email
    device: str  # keyed hash of the device id


def clean_email(email: str) -> str:
    email = email.strip().lower()
    if not EMAIL.match(email):
        raise AuthError("bad_email")
    return email


def mailbox(email: str) -> str:
    """The inbox behind an address: "+tag" and, for Gmail, dots do not make a new person. Used for counting only."""
    local, _, domain = clean_email(email).partition("@")
    local = local.split("+")[0] or local
    if domain in ("gmail.com", "googlemail.com"):
        local, domain = local.replace(".", ""), "gmail.com"
    return f"{local}@{domain}"


def challenge_info(secret: bytes, challenge: str) -> tuple[str, str]:
    """(challenge id, keyed hash of the inbox) of a genuine challenge, for counting attempts."""
    try:
        ch = tokens.verify(secret, "challenge", challenge)
    except tokens.TokenError as e:
        raise AuthError(str(e)) from None
    return str(ch["n"]), tokens.keyed_hash(secret, "email", mailbox(ch["e"]))


def start(secret: bytes, mailer: Mailer, email: str, lang: str = "en") -> str:
    email = clean_email(email)
    code = f"{secrets.randbelow(1_000_000):06d}"
    subject, body = TEXTS.get(lang, TEXTS["en"])
    mailer.send(email, subject, body.format(code=code))
    return tokens.sign(
        secret, "challenge",
        {"e": email, "c": tokens.keyed_hash(secret, "code", code + email), "n": secrets.token_hex(8)}, 15 * 60,
    )


def finish(secret: bytes, challenge: str, code: str, device_id: str) -> str:
    if not DEVICE.match(device_id or ""):
        raise AuthError("bad_device")
    try:
        ch = tokens.verify(secret, "challenge", challenge)
    except tokens.TokenError as e:
        raise AuthError(str(e)) from None
    want = tokens.keyed_hash(secret, "code", code.strip() + ch["e"])
    if not hmac.compare_digest(want.encode(), ch["c"].encode()):
        raise AuthError("bad_code")
    return tokens.sign(
        secret, "session",
        {"s": tokens.keyed_hash(secret, "email", mailbox(ch["e"])), "d": tokens.keyed_hash(secret, "device", device_id)},
        30 * 86400,
    )


def session(secret: bytes, token: str) -> Session:
    try:
        b = tokens.verify(secret, "session", token)
    except tokens.TokenError as e:
        raise AuthError(str(e)) from None
    return Session(b["s"], b["d"])
