"""Line layout: bidi (own UAX #9) + shaping (HarfBuzz) + font fallback -> positioned glyphs -> bitmap."""

from __future__ import annotations

import functools
import pathlib
import unicodedata
from dataclasses import dataclass

import uharfbuzz as hb

from engines.bidi import uax9

from .raster import Bitmap, PolygonPen, fill

FONT_DIR = pathlib.Path(__file__).parent / "fonts"
# Fallback chain: Arabic script (Arabic, Persian, Urdu), Hebrew, then Latin and symbols.
FONT_FILES = ["NotoNaskhArabic-Regular.ttf", "NotoSansHebrew-Regular.ttf", "NotoSans-Regular.ttf"]

DIGITS = {
    "keep": None,
    "latin": "0123456789",
    "arabic": "\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669",
    "persian": "\u06f0\u06f1\u06f2\u06f3\u06f4\u06f5\u06f6\u06f7\u06f8\u06f9",
}


@dataclass
class LoadedFont:
    name: str
    face: hb.Face
    font: hb.Font
    upem: int
    ascender: int
    descender: int
    cmap: set[int]


@functools.lru_cache(maxsize=1)
def fonts() -> list[LoadedFont]:
    out = []
    for fn in FONT_FILES:
        blob = hb.Blob.from_file_path(str(FONT_DIR / fn))
        face = hb.Face(blob)
        font = hb.Font(face)
        ext = font.get_font_extents("ltr")
        out.append(
            LoadedFont(fn, face, font, face.upem, ext.ascender, ext.descender, set(face.unicodes)),
        )
    return out


def _font_for(cp: int) -> int:
    fl = fonts()
    for k, f in enumerate(fl):
        if cp in f.cmap:
            return k
    return len(fl) - 1


def convert_digits(text: str, digits: str) -> str:
    """Documented operation: replace ASCII, Arabic-Indic and Extended Arabic-Indic digits with the chosen set."""
    target = DIGITS.get(digits)
    if target is None:
        return text
    out = []
    for ch in text:
        if ch.isdigit() and unicodedata.decimal(ch, -1) >= 0 and ord(ch) in _DIGIT_CPS:
            out.append(target[unicodedata.decimal(ch)])
        else:
            out.append(ch)
    return "".join(out)


_DIGIT_CPS = set(range(0x30, 0x3A)) | set(range(0x660, 0x66A)) | set(range(0x6F0, 0x6FA))


@dataclass
class Glyph:
    font: int
    gid: int
    x: float  # pen position in pixels from the line's left edge
    y: float  # offset in pixels (positive = up)
    cluster: int  # logical index in the text


@dataclass
class ShapedLine:
    glyphs: list[Glyph]
    width: float
    rtl: bool


def _script_dir(level: int) -> str:
    return "rtl" if level % 2 else "ltr"


def shape(text: str, size_px: float, direction: int = uax9.AUTO, lang: str = "ar") -> ShapedLine:
    """Shape one line. ``direction``: uax9.AUTO, LTR or RTL (paragraph direction)."""
    para = uax9.resolve(text, direction)
    glyphs: list[Glyph] = []
    pen_x = 0.0
    for start, end, level in uax9.runs(para):
        # split the run by font coverage (logical order), then order the pieces visually
        pieces: list[tuple[int, int, int]] = []
        k = start
        while k < end:
            cp = ord(text[k])
            cat = unicodedata.category(text[k])
            f = _font_for(cp) if not cat.startswith("Z") and cat not in ("Mn",) else -1
            if f == -1:
                f = pieces[-1][2] if pieces else _font_for(cp)
            if pieces and pieces[-1][2] == f and pieces[-1][1] == k:
                pieces[-1] = (pieces[-1][0], k + 1, f)
            else:
                pieces.append((k, k + 1, f))
            k += 1
        if level % 2:
            pieces.reverse()
        for ps, pe, f in pieces:
            lf = fonts()[f]
            scale = size_px / lf.upem
            buf = hb.Buffer()
            buf.add_codepoints([ord(c) for c in text], ps, pe - ps)
            buf.direction = _script_dir(level)
            buf.guess_segment_properties()
            buf.direction = _script_dir(level)
            if lang:
                buf.language = lang
            hb.shape(lf.font, buf, {"kern": True, "liga": True})
            for info, pos in zip(buf.glyph_infos, buf.glyph_positions, strict=True):
                glyphs.append(
                    Glyph(f, info.codepoint, pen_x + pos.x_offset * scale, pos.y_offset * scale, info.cluster),
                )
                pen_x += pos.x_advance * scale
    return ShapedLine(glyphs, pen_x, para.level % 2 == 1)


def line_metrics(size_px: float) -> tuple[float, float]:
    """(ascent, descent) in pixels, the max over the fallback fonts."""
    asc = max(f.ascender * size_px / f.upem for f in fonts())
    desc = max(-f.descender * size_px / f.upem for f in fonts())
    return asc, desc


def draw(bitmap: Bitmap, line: ShapedLine, x: float, baseline: float, size_px: float, bold: bool = False) -> None:
    for g in line.glyphs:
        lf = fonts()[g.font]
        scale = size_px / lf.upem
        offsets = (0.0, 0.6) if bold else (0.0,)
        for dx in offsets:
            pen = PolygonPen(scale, x + g.x + dx, baseline - g.y)
            lf.font.draw_glyph_with_pen(g.gid, pen)
            pen.closePath()
            fill(bitmap, pen.contours)
