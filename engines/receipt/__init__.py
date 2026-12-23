"""RTL Receipt engine: Arabic, Persian, Urdu and Hebrew on ESC/POS receipt and ZPL label printers."""

from .document import QR, WIDTHS, Feed, Pair, Receipt, Rule, Text, render

__all__ = ["QR", "WIDTHS", "Feed", "Pair", "Receipt", "Rule", "Text", "render"]
