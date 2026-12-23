"""Configuration from environment variables only. A bad value stops start-up and names the variable, never its value."""

from __future__ import annotations

import os
from dataclasses import dataclass


class ConfigError(RuntimeError):
    pass


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        v = int(raw)
    except ValueError:
        raise ConfigError(f"{name} must be an integer") from None
    if v <= 0:
        raise ConfigError(f"{name} must be positive")
    return v


@dataclass(frozen=True)
class Config:
    env: str
    max_upload_bytes: int
    allowed_origins: tuple[str, ...]
    token_secret: bytes
    licence_public_key: str
    licence_signing_key: str
    gas_url: str
    gas_secret: str
    brevo_api_key: str
    sender_email: str
    paddle_webhook_secret: str
    paddle_api_key: str
    paddle_api_base: str
    pii_upstream_url: str


def _https(name: str, default: str = "") -> str:
    v = os.environ.get(name, default).strip()
    if v and not v.startswith("https://"):
        raise ConfigError(f"{name} must start with https://")
    return v


def load() -> Config:
    env = os.environ.get("ENV", "dev")
    if env not in ("dev", "prod", "test"):
        raise ConfigError("ENV must be dev, prod or test")
    secret = os.environ.get("TOKEN_SECRET", "")
    if env == "prod" and len(secret) < 32:
        raise ConfigError("TOKEN_SECRET must be set (32 characters or more) in prod")
    priv = os.environ.get("LICENCE_SIGNING_KEY", "")
    pub = os.environ.get("LICENCE_PUBLIC_KEY", "")
    seed = os.environ.get("LICENCE_SEED", "")
    if seed and not priv:
        from .licence import LicenceError, keypair_from_seed

        try:
            priv, pub = keypair_from_seed(seed)
        except LicenceError:
            raise ConfigError("LICENCE_SEED must be 32 characters or more") from None
    origins = tuple(o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o.strip())
    return Config(
        env=env,
        max_upload_bytes=_int("MAX_UPLOAD_BYTES", 10 * 1024 * 1024),
        allowed_origins=origins,
        token_secret=(secret or "dev-only-secret-not-for-production-use").encode(),
        licence_public_key=pub,
        licence_signing_key=priv,
        gas_url=_https("GAS_URL"),
        gas_secret=os.environ.get("GAS_SECRET", ""),
        brevo_api_key=os.environ.get("BREVO_API_KEY", ""),
        sender_email=os.environ.get("SENDER_EMAIL", ""),
        paddle_webhook_secret=os.environ.get("PADDLE_WEBHOOK_SECRET", ""),
        paddle_api_key=os.environ.get("PADDLE_API_KEY", ""),
        paddle_api_base=_https("PADDLE_API_BASE", "https://sandbox-api.paddle.com"),
        pii_upstream_url=_https("PII_UPSTREAM_URL"),
    )
