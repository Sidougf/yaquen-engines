"""Text of a PDF page grouped by marked-content id, in logical (reading) order.

pdfminer.six lays characters out by position; we keep each character's MCID, group characters into lines, and turn
each line's visual order (left to right on the page) back into logical order with our bidi algorithm. Arabic
presentation forms are folded to the base letters (NFKC), so copied text and screen readers get real letters.
"""

from __future__ import annotations

import io
import statistics
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from pdfminer.converter import PDFPageAggregator
from pdfminer.layout import LAParams, LTChar, LTComponent, LTContainer, LTImage
from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
from pdfminer.pdfpage import PDFPage

from engines.bidi import uax9


@dataclass
class Char:
    text: str
    x0: float
    x1: float
    y0: float
    y1: float
    size: float
    mcid: int | None
    bold: bool = False


@dataclass
class Line:
    chars: list[Char]
    rtl: bool
    text: str  # logical order

    @property
    def top(self) -> float:
        return max(c.y1 for c in self.chars)

    @property
    def bottom(self) -> float:
        return min(c.y0 for c in self.chars)

    @property
    def left(self) -> float:
        return min(c.x0 for c in self.chars)

    @property
    def right(self) -> float:
        return max(c.x1 for c in self.chars)

    @property
    def size(self) -> float:
        return statistics.median(c.size for c in self.chars)

    @property
    def bold(self) -> bool:
        return sum(c.bold for c in self.chars) * 2 > len(self.chars)

    @property
    def mcids(self) -> list[int]:
        seen: list[int] = []
        for c in sorted(self.chars, key=lambda c: c.x0, reverse=self.rtl):
            if c.mcid is not None and c.mcid not in seen:
                seen.append(c.mcid)
        return seen


@dataclass
class PageText:
    width: float
    height: float
    lines: list[Line] = field(default_factory=list)
    images: list[tuple[int | None, tuple[float, float, float, float]]] = field(default_factory=list)


class _Aggregator(PDFPageAggregator):
    """Keeps the MCID of the marked-content sequence each character was drawn in."""

    def __init__(self, rsrcmgr: PDFResourceManager, laparams: LAParams | None) -> None:
        super().__init__(rsrcmgr, laparams=laparams)
        self._mc: list[int | None] = []
        self.chars: list[Char] = []
        self.images: list[tuple[int | None, tuple[float, float, float, float]]] = []

    def begin_tag(self, tag: Any, props: Any = None) -> None:
        mcid = None
        if isinstance(props, dict) and "MCID" in props:
            mcid = int(props["MCID"])
        elif self._mc:
            mcid = self._mc[-1]
        self._mc.append(mcid)

    def end_tag(self) -> None:
        if self._mc:
            self._mc.pop()

    def render_char(self, *args: Any, **kw: Any) -> float:
        before = len(self.cur_item._objs)
        adv: float = super().render_char(*args, **kw)
        for obj in self.cur_item._objs[before:]:
            if isinstance(obj, LTChar):
                obj.mcid = self._mc[-1] if self._mc else None  # type: ignore[attr-defined]
        return adv

    def render_image(self, name: Any, stream: Any) -> None:
        before = len(self.cur_item._objs)
        super().render_image(name, stream)
        for obj in self.cur_item._objs[before:]:
            if isinstance(obj, LTImage):
                self.images.append((self._mc[-1] if self._mc else None, (obj.x0, obj.y0, obj.x1, obj.y1)))


def _collect(obj: LTComponent, out: list[Char]) -> None:
    if isinstance(obj, LTChar):
        t = unicodedata.normalize("NFKC", obj.get_text())
        if t.strip() or t == " ":
            bold = "bold" in obj.fontname.lower() or "black" in obj.fontname.lower()
            out.append(Char(t, obj.x0, obj.x1, obj.y0, obj.y1, obj.size, getattr(obj, "mcid", None), bold))
    elif isinstance(obj, LTContainer):
        for child in obj:
            _collect(child, out)


def is_rtl_text(s: str) -> bool:
    r = sum(1 for c in s if unicodedata.bidirectional(c) in ("R", "AL"))
    lt = sum(1 for c in s if unicodedata.bidirectional(c) == "L" and c.isalpha())
    return r > lt


def logical_line(chars: list[Char], para_rtl: bool | None = None) -> tuple[str, bool]:
    """Characters of one line (any order) -> (logical text, rtl). ``para_rtl`` is the paragraph direction (from the
    line's alignment on the page); None = from the letters. Each glyph stays one unit, so a ligature glyph whose text
    is two letters (lam-alef) keeps its letters in order."""
    vis = sorted(chars, key=lambda c: (c.x0 + c.x1) / 2)
    units: list[str] = []
    for k, c in enumerate(vis):
        if k and c.x0 - vis[k - 1].x1 > 0.25 * max(c.size, 1) and not c.text.isspace() and not units[-1].isspace():
            units.append(" ")
        units.append(c.text)
    visual = "".join(units)
    rtl = is_rtl_text(visual) if para_rtl is None else para_rtl
    if not any(unicodedata.bidirectional(c) in ("R", "AL") for c in visual):
        return visual, rtl
    proxy = "".join(u[0] for u in units)  # one character per glyph for the bidi algorithm
    # Display is an involution for the usual two levels: applying the reordering to the visual line gives the
    # logical line, with the same paragraph direction.
    para = uax9.resolve(proxy, uax9.RTL if rtl else uax9.LTR)
    order = uax9.visual_order(para)
    return "".join(units[i] for i in order), rtl


def _lines(chars: list[Char]) -> list[Line]:
    """Group characters into lines by vertical overlap; a wide horizontal gap starts another line (columns)."""
    chars = sorted(chars, key=lambda c: (-(c.y0 + c.y1) / 2, c.x0))
    rows: list[list[Char]] = []
    for c in chars:
        mid = (c.y0 + c.y1) / 2
        for g in rows:
            if min(x.y0 for x in g) <= mid <= max(x.y1 for x in g):
                g.append(c)
                break
        else:
            rows.append([c])
    out: list[Line] = []
    for row in rows:
        row.sort(key=lambda c: c.x0)
        seg: list[Char] = [row[0]]
        for c in row[1:]:
            if c.x0 - seg[-1].x1 > 3 * max(c.size, seg[-1].size):
                out.append(_mk(seg))
                seg = [c]
            else:
                seg.append(c)
        out.append(_mk(seg))
    return [ln for ln in out if ln.text]


def _mk(seg: list[Char], para_rtl: bool | None = None) -> Line:
    text, rtl = logical_line(seg, para_rtl)
    return Line(seg, rtl, " ".join(text.split()))


def redo(line: Line, para_rtl: bool) -> Line:
    """Recompute a line's logical text once its paragraph direction is known."""
    return _mk(line.chars, para_rtl)


def extract(data: bytes) -> list[PageText]:
    rsrc = PDFResourceManager()
    dev = _Aggregator(rsrc, LAParams())
    interp = PDFPageInterpreter(rsrc, dev)
    pages: list[PageText] = []
    for page in PDFPage.get_pages(io.BytesIO(data)):
        dev.chars = []
        dev.images = []
        interp.process_page(page)
        layout = dev.get_result()
        chars: list[Char] = []
        _collect(layout, chars)
        x0, y0, x1, y1 = page.mediabox
        pt = PageText(x1 - x0, y1 - y0, _lines(chars), list(dev.images))
        pages.append(pt)
    return pages
