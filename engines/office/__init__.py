"""RTL Office Mirror: DOCX, PPTX and XLSX after translation into Arabic, Persian, Urdu or Hebrew."""

from __future__ import annotations

import html
import re
from dataclasses import asdict
from typing import Any

from . import docx, pptx, xlsx
from .ooxml import OfficeError, open_package, parse

KINDS = {"docx", "pptx", "xlsx"}


def detect(data: bytes) -> str:
    z = open_package(data)
    names = set(z.namelist())
    if "word/document.xml" in names:
        return "docx"
    if "ppt/presentation.xml" in names:
        return "pptx"
    if "xl/workbook.xml" in names:
        return "xlsx"
    raise OfficeError("unknown_office_type")


_TEXT_PARTS = re.compile(r"word/(?!theme|styles|settings|fontTable|webSettings)[^/]+\.xml$|word/(?:charts|diagrams)/[^/]+\.xml$"
                         r"|ppt/(?:slides|notesSlides|comments|charts|diagrams)/[^/]+\.xml$"
                         r"|xl/(?:sharedStrings|workbook)\.xml$|xl/(?:worksheets|drawings|charts)/[^/]+\.xml$")
_RTL_LETTER = re.compile("[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]")


def has_rtl_text(data: bytes) -> bool:
    """Whether the file holds any Arabic, Persian, Urdu or Hebrew text: otherwise it is not the translated file."""
    z = open_package(data)
    for name in z.namelist():
        if _TEXT_PARTS.match(name):
            raw = z.read(name)
            text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", "replace")
            if _RTL_LETTER.search(html.unescape(text) if "&#" in text else text):
                return True
            parse(raw)  # a damaged part is an unreadable file, not a file without right-to-left text
    return False


def mirror(data: bytes, scope: str = "auto", lang: str = "auto") -> tuple[bytes, str, dict[str, Any]]:
    """scope "auto": right-to-left content only, and a file without any is returned unchanged; "all": everything.
    lang: language tag for right-to-left runs that have none; "auto" detects ar, fa, ur or he."""
    kind = detect(data)
    if scope == "auto" and not has_rtl_text(data):
        return data, kind, {}
    if kind == "docx":
        out, st = docx.mirror(data, scope, lang)
        return out, kind, asdict(st)
    if kind == "pptx":
        out, sp = pptx.mirror(data)
        return out, kind, asdict(sp)
    out, sx = xlsx.mirror(data)
    return out, kind, asdict(sx)


__all__ = ["KINDS", "OfficeError", "detect", "has_rtl_text", "mirror"]
