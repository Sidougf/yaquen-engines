"""Language of a text from its letters: Arabic, Persian, Urdu, Hebrew, else Latin script (French or English)."""

from __future__ import annotations

import unicodedata

PERSIAN = set("پچژگکی")
URDU = set("ٹڈڑںےہ")
FRENCH_HINTS = (" le ", " la ", " les ", " des ", " est ", " et ", " une ", " du ", "é", "è", "à", "ç")


def detect_lang(text: str, default: str = "ar") -> str:
    ar = he = lat = 0
    ur = fa = 0
    for c in text:
        b = unicodedata.bidirectional(c)
        if b == "AL":
            ar += 1
            if c in URDU:
                ur += 1
            elif c in PERSIAN:
                fa += 1
        elif b == "R":
            he += 1
        elif b == "L" and c.isalpha():
            lat += 1
    if not (ar or he or lat):
        return default
    if he > ar and he > lat:
        return "he"
    if ar >= lat and ar:
        if ur >= 2:
            return "ur"
        if fa >= 2:
            return "fa"
        return "ar"
    low = f" {text.lower()} "
    return "fr" if sum(h in low for h in FRENCH_HINTS) >= 2 else "en"
