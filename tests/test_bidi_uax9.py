"""UAX #9 conformance: every line of the official BidiCharacterTest.txt for Python's Unicode version."""

import pathlib
import unicodedata

from engines.bidi import uax9

DATA = pathlib.Path(__file__).parent / "fixtures" / "BidiCharacterTest-15.1.txt"


def _cases():
    for line in DATA.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        cps, pdir, plevel, levels, order = line.split(";")
        text = "".join(chr(int(c, 16)) for c in cps.split())
        yield text, int(pdir), int(plevel), levels.split(), [int(x) for x in order.split()]


def test_unicode_version_matches_fixture():
    assert unicodedata.unidata_version == "15.1.0"


def test_bidi_character_test_all_lines():
    total = 0
    bad = []
    for text, pdir, plevel, levels, order in _cases():
        total += 1
        p = uax9.resolve(text, pdir)
        got_levels = ["x" if p.removed[i] else str(lv) for i, lv in enumerate(uax9.line_levels(p, 0, len(text)))]
        got_order = uax9.visual_order(p)
        if p.level != plevel or got_levels != levels or got_order != order:
            bad.append((text, pdir))
    assert total > 90000
    assert not bad, f"{len(bad)} of {total} lines differ, first: {[hex(ord(c)) for c in bad[0][0]]} dir {bad[0][1]}"


def test_reorder_arabic_with_numbers():
    # logical: Arabic word, space, digits, space, Arabic word -> displayed right to left, digits stay left to right
    s = "\u0633\u0639\u0631 120 \u062f\u062c"
    assert uax9.reorder(s, uax9.RTL) == "\u062c\u062f 120 \u0631\u0639\u0633"
