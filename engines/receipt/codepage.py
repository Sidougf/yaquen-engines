"""Code-page text output for printers without raster speed: Arabic in CP864 (presentation forms, visual order).

Joining forms are derived from Unicode compatibility decompositions (<isolated>, <final>, <initial>, <medial>) of the
Arabic Presentation Forms-B block, so no table is typed by hand. Characters the code page lacks become '?'.
"""

from __future__ import annotations

import functools
import unicodedata

from engines.bidi import uax9

_FORMS = ("isolated", "final", "initial", "medial")


@functools.lru_cache(maxsize=1)
def _tables() -> tuple[dict[tuple[str, str], str], set[str], set[str]]:
    forms: dict[tuple[str, str], str] = {}
    for cp in range(0xFE70, 0xFEFF):
        ch = chr(cp)
        d = unicodedata.decomposition(ch)
        if not d.startswith("<"):
            continue
        tag, *codes = d.split()
        tag = tag.strip("<>")
        base = "".join(chr(int(c, 16)) for c in codes)
        if tag in _FORMS:
            forms[(base, tag)] = ch
    dual = {b for (b, t) in forms if t in ("initial", "medial") and len(b) == 1}
    joining = {b for (b, t) in forms if len(b) == 1}
    return forms, dual, joining


def _transparent(ch: str) -> bool:
    return unicodedata.category(ch) == "Mn"


def shape_forms(text: str) -> str:
    """Logical Arabic text -> presentation forms (still logical order), with the lam-alef ligatures."""
    forms, dual, joining = _tables()
    chars = list(text)
    out: list[str] = []
    k = 0
    n = len(chars)

    def prev_joins(i: int) -> bool:
        j = i - 1
        while j >= 0 and _transparent(chars[j]):
            j -= 1
        return j >= 0 and chars[j] in dual

    def next_joins(i: int) -> bool:
        j = i + 1
        while j < n and _transparent(chars[j]):
            j += 1
        return j < n and chars[j] in joining

    while k < n:
        ch = chars[k]
        if ch == "\u0644" and k + 1 < n and (ch + chars[k + 1], "isolated") in forms:
            lig = ch + chars[k + 1]
            tag = "final" if prev_joins(k) else "isolated"
            out.append(forms.get((lig, tag), forms[(lig, "isolated")]))
            k += 2
            continue
        if ch not in joining:
            out.append(ch)
            k += 1
            continue
        p = prev_joins(k)
        nx = next_joins(k) and ch in dual
        tag = "medial" if p and nx else "final" if p else "initial" if nx else "isolated"
        out.append(forms.get((ch, tag)) or forms.get((ch, "isolated"), ch))
        k += 1
    return "".join(out)


def cp864_line(text: str, direction: int = uax9.RTL) -> bytes:
    visual = uax9.reorder_mirrored(shape_forms(text), direction)
    return visual.encode("cp864", errors="replace")


def document(lines: list[str], direction: int = uax9.RTL) -> bytes:
    """ESC t 63 selects CP864 on many Epson-compatible printers; the table number differs by model."""
    out = b"\x1b@" + b"\x1bt\x3f"
    for line in lines:
        out += cp864_line(line, direction) + b"\n"
    return out + b"\n\n\n\x1dV\x42\x00"
