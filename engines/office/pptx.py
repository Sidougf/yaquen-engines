"""PPTX mirroring after translation into an RTL language.

- shapes, pictures, groups, tables and charts on slides, layouts and masters: x' = W - x - w (W = slide width; inside
  a group, the group's child box); rotation negated; connectors flipped; directional shapes (arrows, chevrons) flipped.
  Pictures are moved, never flipped (a photo or logo must not become a mirror image).
- text: paragraphs holding an RTL letter or no letter get rtl="1" and their alignment left/right swapped.
- tables: rtl="1" (columns right to left).
- charts (column, line, area): category axis reversed and value axis moved to the right; legend left/right swapped.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from lxml import etree

from .ooxml import A, C, OfficeError, P, open_package, parse, q, rewrite, strong_dir

FULL = 21600000  # 360 degrees in 60000ths
DIRECTIONAL = {
    "rightArrow", "leftArrow", "chevron", "homePlate", "notchedRightArrow", "stripedRightArrow", "curvedRightArrow",
    "curvedLeftArrow", "bentArrow", "uturnArrow", "rightArrowCallout", "leftArrowCallout", "leftRightArrow",
    "flowChartPunchedTape", "rtTriangle", "pie", "chord", "blockArc",
}
SLIDE_PART = re.compile(r"^ppt/(slides|slideLayouts|slideMasters)/[^/]+\.xml$")
CHART_PART = re.compile(r"^(ppt|xl|word)/charts/chart\d+\.xml$")


@dataclass
class Stats:
    shapes: int = 0
    paragraphs: int = 0
    tables: int = 0
    charts: int = 0
    pictures_moved_not_flipped: int = 0
    parts: list[str] = field(default_factory=list)


def _xfrm_of(el: etree._Element) -> etree._Element | None:
    tag = etree.QName(el).localname
    if tag == "graphicFrame":
        return el.find(q(P, "xfrm"))
    if tag == "grpSp":
        sppr = el.find(q(P, "grpSpPr"))
    else:
        sppr = el.find(q(P, "spPr"))
    return None if sppr is None else sppr.find(q(A, "xfrm"))


def _mirror_tree(container: etree._Element, box_x: int, box_w: int, stats: Stats) -> bool:
    changed = False
    for el in container:
        if not isinstance(el.tag, str):
            continue
        tag = etree.QName(el).localname
        if tag not in ("sp", "pic", "grpSp", "graphicFrame", "cxnSp"):
            continue
        xf = _xfrm_of(el)
        if xf is not None:
            off = xf.find(q(A, "off"))
            ext = xf.find(q(A, "ext"))
            if off is not None and ext is not None:
                x = int(off.get("x", "0"))
                cx = int(ext.get("cx", "0"))
                off.set("x", str(2 * box_x + box_w - x - cx))
                rot = int(xf.get("rot", "0"))
                if rot:
                    xf.set("rot", str((FULL - rot) % FULL))
                if tag == "cxnSp" or (tag == "sp" and _directional(el)):
                    xf.set("flipH", "0" if xf.get("flipH") in ("1", "true") else "1")
                if tag == "pic":
                    stats.pictures_moved_not_flipped += 1
                stats.shapes += 1
                changed = True
        if tag == "grpSp" and xf is not None:
            ch_off = xf.find(q(A, "chOff"))
            ch_ext = xf.find(q(A, "chExt"))
            if ch_off is not None and ch_ext is not None:
                changed |= _mirror_tree(el, int(ch_off.get("x", "0")), int(ch_ext.get("cx", "0")), stats)
    return changed


def _directional(sp: etree._Element) -> bool:
    geom = sp.find(f"{q(P, 'spPr')}/{q(A, 'prstGeom')}")
    return geom is not None and geom.get("prst") in DIRECTIONAL


def _mirror_text(root: etree._Element, stats: Stats) -> bool:
    changed = False
    for p in root.iter(q(A, "p")):
        text = "".join(t.text or "" for t in p.iter(q(A, "t")))
        if strong_dir(text) == "L":
            continue
        ppr = p.find(q(A, "pPr"))
        if ppr is None:
            ppr = etree.Element(q(A, "pPr"))
            p.insert(0, ppr)
        did = False
        if ppr.get("rtl") not in ("1", "true"):
            ppr.set("rtl", "1")
            algn = ppr.get("algn", "l")
            ppr.set("algn", {"l": "r", "r": "l"}.get(algn, algn))
            did = True
        if did:
            stats.paragraphs += 1
            changed = True
    for tblpr in root.iter(q(A, "tblPr")):
        if tblpr.get("rtl") not in ("1", "true"):
            tblpr.set("rtl", "1")
            stats.tables += 1
            changed = True
    return changed


def mirror_chart(root: etree._Element) -> bool:
    plot = root.find(f".//{q(C, 'plotArea')}")
    if plot is None:
        return False
    horizontal = False
    for bar in plot.findall(q(C, "barChart")) + plot.findall(q(C, "bar3DChart")):
        bd = bar.find(q(C, "barDir"))
        if bd is None or bd.get("val") == "col":
            horizontal = True
    if plot.find(q(C, "lineChart")) is not None or plot.find(q(C, "areaChart")) is not None:
        horizontal = True
    changed = False
    if horizontal:
        for ax in plot.findall(q(C, "catAx")) + plot.findall(q(C, "dateAx")):
            sc = ax.find(q(C, "scaling"))
            if sc is None:
                continue
            o = sc.find(q(C, "orientation"))
            if o is None:
                o = etree.SubElement(sc, q(C, "orientation"))
                o.set("val", "minMax")
            if o.get("val") != "maxMin":
                o.set("val", "maxMin")
                changed = True
                for va in plot.findall(q(C, "valAx")):
                    cr = va.find(q(C, "crosses"))
                    if cr is not None and cr.get("val") == "autoZero":
                        cr.set("val", "max")
    leg = root.find(f".//{q(C, 'legend')}/{q(C, 'legendPos')}")
    if leg is not None and leg.get("val") in ("l", "r"):
        leg.set("val", "r" if leg.get("val") == "l" else "l")
        changed = True
    return changed


def mirror(data: bytes) -> tuple[bytes, Stats]:
    z = open_package(data)
    if "ppt/presentation.xml" not in z.namelist():
        raise OfficeError("not_pptx")
    pres = parse(z.read("ppt/presentation.xml"))
    sz = pres.find(q(P, "sldSz"))
    width = int(sz.get("cx", "12192000")) if sz is not None else 12192000
    stats = Stats()

    def select(name: str) -> bool:
        return bool(SLIDE_PART.match(name) or CHART_PART.match(name))

    def tf(name: str, root: etree._Element) -> bool:
        if CHART_PART.match(name):
            if mirror_chart(root):
                stats.charts += 1
                return True
            return False
        changed = False
        tree = root.find(f"{q(P, 'cSld')}/{q(P, 'spTree')}")
        if tree is not None:
            changed |= _mirror_tree(tree, 0, width, stats)
        changed |= _mirror_text(root, stats)
        return changed

    out, parts = rewrite(data, select, tf)
    stats.parts = parts
    return out, stats
