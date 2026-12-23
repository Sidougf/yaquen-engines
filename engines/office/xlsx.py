"""XLSX mirroring: every worksheet view right to left (Excel then mirrors columns, drawings and charts placement);
charts get their category axis reversed (see pptx.mirror_chart). Cell values, formulas and styles are not touched."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from lxml import etree

from .ooxml import OfficeError, S, open_package, q, rewrite
from .pptx import CHART_PART, mirror_chart

SHEET = re.compile(r"^xl/worksheets/sheet\d+\.xml$")


@dataclass
class Stats:
    sheets: int = 0
    charts: int = 0
    parts: list[str] = field(default_factory=list)


def mirror(data: bytes) -> tuple[bytes, Stats]:
    z = open_package(data)
    if "xl/workbook.xml" not in z.namelist():
        raise OfficeError("not_xlsx")
    stats = Stats()

    def select(name: str) -> bool:
        return bool(SHEET.match(name) or CHART_PART.match(name))

    def tf(name: str, root: etree._Element) -> bool:
        if CHART_PART.match(name):
            if mirror_chart(root):
                stats.charts += 1
                return True
            return False
        views = root.find(q(S, "sheetViews"))
        if views is None:
            views = etree.Element(q(S, "sheetViews"))
            etree.SubElement(views, q(S, "sheetView")).set("workbookViewId", "0")
            # sheetViews comes after sheetPr and dimension
            pos = 0
            for k, ch in enumerate(root):
                if isinstance(ch.tag, str) and etree.QName(ch).localname in ("sheetPr", "dimension"):
                    pos = k + 1
            root.insert(pos, views)
        changed = False
        for v in views.findall(q(S, "sheetView")):
            if v.get("rightToLeft") not in ("1", "true"):
                v.set("rightToLeft", "1")
                changed = True
        if changed:
            stats.sheets += 1
        return changed

    out, parts = rewrite(data, select, tf)
    stats.parts = parts
    return out, stats
