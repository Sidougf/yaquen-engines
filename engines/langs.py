"""Language of a text from its letters and most common words.

Arabic, Persian, Urdu and Hebrew come from the script and its own letters; Spanish, Portuguese, French and English from
function words and accented letters. Latin text without enough evidence takes the caller's default.
"""

from __future__ import annotations

import re
import unicodedata

PERSIAN = frozenset("پچژگکی")
URDU = frozenset("ٹڈڑںےہ")
RTL_LANGS = frozenset({"ar", "fa", "ur", "he"})
TAGS = {"ar": "ar-SA", "fa": "fa-IR", "ur": "ur-PK", "he": "he-IL",
        "es": "es-ES", "pt": "pt-BR", "fr": "fr-FR", "en": "en-US"}  # Office writes a language with a region

_WORDS = {
    "es": "el la los las un una unos unas de del al y o que en es son para por con su sus se no como más pero este esta entre sobre",
    "pt": "o a os as um uma uns umas de do da dos das ao à e ou que em no na nos nas é são para por pelo pela com seu sua se não como mais mas " \
          "este esta entre sobre você",
    "fr": "le la les un une des de du au aux et ou que qui en est sont dans pour par avec son sa ses se ne pas ce cette comme plus mais sur nous vous il elle",
    "en": "the a an of to and or that in is are was for by with his her its on not as more but this these from at be it you we",
}
_HINTS = {
    "es": r"[ñ¿¡]|\w{2,}(?:ción|ciones)\b",
    "pt": r"[ãõ]|\w{2,}(?:ção|ções)\b",
    "fr": r"[œèùû]|\b(?:l|d|qu|n|s|c|j)['’]\w",
    "en": r"\w{3,}(?:ing|tion)s?\b.{0,40}\b(?:the|of|and)\b",
}
_SETS = {k: frozenset(v.split()) for k, v in _WORDS.items()}
_RX = {k: re.compile(v, re.IGNORECASE) for k, v in _HINTS.items()}


def latin_lang(text: str) -> str | None:
    """es, pt, fr or en; None when the text does not show it clearly."""
    words = re.findall(r"[^\W\d_]+", text.lower())
    score = {k: sum(w in s for w in words) + 2 * len(_RX[k].findall(text)) for k, s in _SETS.items()}
    first, second = sorted(score.values(), reverse=True)[:2]
    if first < 2 or first == second:
        return None
    return max(score, key=lambda k: score[k])


def detect_lang(text: str, default: str = "ar") -> str:
    ar = he = lat = ur = fa = 0
    for c in text:
        b = unicodedata.bidirectional(c)
        if b == "AL":
            ar += 1
            ur += c in URDU
            fa += c in PERSIAN
        elif b == "R":
            he += 1
        elif b == "L" and c.isalpha():
            lat += 1
    if not (ar or he or lat):
        return default
    if he > ar and he > lat:
        return "he"
    if ar and ar >= lat:
        # A borrowed name with one or two Persian letters does not make an Arabic text Persian.
        enough = max(2, 0.04 * ar)
        return "ur" if ur >= enough else "fa" if fa >= enough else "ar"
    return latin_lang(text) or (default if default not in RTL_LANGS else "en")


def rtl_lang(text: str) -> str:
    """The right-to-left language of a mixed text, from its right-to-left letters only."""
    return detect_lang("".join(c for c in text if unicodedata.bidirectional(c) in ("AL", "R")))
