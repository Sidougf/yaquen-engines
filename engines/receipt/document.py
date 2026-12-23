"""Receipt model and renderer: items -> one 1-bit bitmap the width of the printer head."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal

import numpy as np
import qrcode

from engines.bidi import uax9

from . import layout
from .raster import Bitmap, blank

Align = Literal["start", "center", "end"]

# Common print widths in dots (203 dpi heads): 58 mm paper = 384, 80 mm paper = 576.
WIDTHS = {"58mm": 384, "80mm": 576}


@dataclass
class Text:
    text: str
    size: int = 24
    align: Align = "start"
    bold: bool = False


@dataclass
class Pair:
    """Two parts on one line: ``label`` at the start edge, ``value`` at the end edge (mirrored for RTL)."""

    label: str
    value: str
    size: int = 24
    bold: bool = False


@dataclass
class Rule:
    thickness: int = 2


@dataclass
class Feed:
    dots: int = 24


@dataclass
class QR:
    data: str
    module: int = 4
    align: Align = "center"


Item = Text | Pair | Rule | Feed | QR


@dataclass
class Receipt:
    items: list[Item] = field(default_factory=list)
    width: int = 576
    direction: int = uax9.RTL
    digits: str = "keep"
    margin: int = 8
    lang: str = "ar"


def _wrap(text: str, size: int, max_w: float, direction: int, lang: str) -> list[str]:
    words = text.split(" ")
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = w if not cur else cur + " " + w
        if not cur or layout.shape(cand, size, direction, lang).width <= max_w:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def _x_for(align: Align, rtl: bool, w: float, avail_l: float, avail_r: float) -> float:
    if align == "center":
        return avail_l + (avail_r - avail_l - w) / 2
    at_right = (align == "start") == rtl
    return avail_r - w if at_right else avail_l


MAX_ROWS = 20_000  # 2.5 m of paper at 8 dots per mm


class _Strips(list[Bitmap]):
    """Refuses a receipt whose image would grow without bound."""

    rows = 0

    def append(self, bm: Bitmap) -> None:
        self.rows += bm.shape[0]
        if self.rows > MAX_ROWS:
            raise ValueError("receipt_too_long")
        super().append(bm)


def render(r: Receipt) -> Bitmap:
    strips = _Strips()
    left, right = r.margin, r.width - r.margin
    for it in r.items:
        if isinstance(it, Text):
            text = layout.convert_digits(it.text, r.digits)
            para_dir = uax9.resolve(text, r.direction).level  # 0 or 1 for the whole paragraph
            direction = uax9.RTL if para_dir % 2 else uax9.LTR
            asc, desc = layout.line_metrics(it.size)
            h = int(math.ceil(asc + desc)) + 2
            for line in _wrap(text, it.size, right - left, direction, r.lang):
                shaped = layout.shape(line, it.size, direction, r.lang)
                bm = blank(r.width, h)
                x = _x_for(it.align, shaped.rtl, shaped.width, left, right)
                layout.draw(bm, shaped, x, asc + 1, it.size, it.bold)
                strips.append(bm)
        elif isinstance(it, Pair):
            label = layout.convert_digits(it.label, r.digits)
            value = layout.convert_digits(it.value, r.digits)
            asc, desc = layout.line_metrics(it.size)
            h = int(math.ceil(asc + desc)) + 2
            bm = blank(r.width, h)
            rtl = r.direction == uax9.RTL
            a = layout.shape(label, it.size, r.direction, r.lang)
            b = layout.shape(value, it.size, r.direction, r.lang)
            layout.draw(bm, a, right - a.width if rtl else left, asc + 1, it.size, it.bold)
            layout.draw(bm, b, left if rtl else right - b.width, asc + 1, it.size, it.bold)
            strips.append(bm)
        elif isinstance(it, Rule):
            bm = blank(r.width, it.thickness + 8)
            bm[4 : 4 + it.thickness, left:right] = 1
            strips.append(bm)
        elif isinstance(it, Feed):
            strips.append(blank(r.width, it.dots))
        elif isinstance(it, QR):
            q = qrcode.QRCode(border=2, error_correction=qrcode.constants.ERROR_CORRECT_M)
            q.add_data(it.data.encode("utf-8"))
            q.make(fit=True)
            m = np.array(q.get_matrix(), dtype=np.uint8)
            img = np.kron(m, np.ones((it.module, it.module), dtype=np.uint8))
            qw = img.shape[1]
            if qw > right - left:
                raise ValueError("qr_too_wide")
            bm = blank(r.width, img.shape[0])
            x = int(_x_for(it.align, r.direction == uax9.RTL, qw, left, right))
            bm[:, x : x + qw] = img
            strips.append(bm)
    if not strips:
        return blank(r.width, 1)
    return np.vstack(strips)
