"""ZATCA-style simplified tax invoice QR: TLV (tag, length, value) of UTF-8 values, base64 encoded.

Tags 1 to 5 as in the ZATCA E-invoicing Detailed Technical Guideline (seller name, VAT registration number, time
stamp, invoice total with VAT, VAT total). This makes the QR content only; it is not a ZATCA certification.
"""

from __future__ import annotations

import base64
import re
from datetime import datetime

_VAT = re.compile(r"^3\d{13}3$")
_AMOUNT = re.compile(r"^\d+(\.\d{1,2})?$")


class ZatcaError(ValueError):
    pass


def _tlv(tag: int, value: str) -> bytes:
    b = value.encode("utf-8")
    if len(b) > 255:
        raise ZatcaError(f"tag_{tag}_too_long")
    return bytes([tag, len(b)]) + b


def tlv_base64(seller: str, vat_number: str, timestamp: datetime, total: str, vat_total: str) -> str:
    if not seller.strip():
        raise ZatcaError("seller_empty")
    if not _VAT.match(vat_number):
        raise ZatcaError("vat_number_format")  # 15 digits, first and last digit 3
    if timestamp.tzinfo is None:
        raise ZatcaError("timestamp_needs_timezone")
    for a in (total, vat_total):
        if not _AMOUNT.match(a):
            raise ZatcaError("amount_format")
    ts = timestamp.isoformat().replace("+00:00", "Z")
    raw = _tlv(1, seller) + _tlv(2, vat_number) + _tlv(3, ts) + _tlv(4, total) + _tlv(5, vat_total)
    return base64.b64encode(raw).decode("ascii")


def decode(b64: str) -> dict[int, str]:
    raw = base64.b64decode(b64)
    out: dict[int, str] = {}
    k = 0
    while k < len(raw):
        tag, ln = raw[k], raw[k + 1]
        out[tag] = raw[k + 2 : k + 2 + ln].decode("utf-8")
        k += 2 + ln
    return out
