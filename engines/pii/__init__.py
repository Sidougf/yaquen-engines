"""Maghreb PII Shield: finds and masks personal data in Arabic, French and mixed text, documents and AI prompts."""

from .detectors import Finding, detect
from .shield import Masked, mask, open_vault, seal, unmask

__all__ = ["Finding", "Masked", "detect", "mask", "open_vault", "seal", "unmask"]
