"""RTL Office Mirror: DOCX, PPTX and XLSX after translation into Arabic, Persian, Urdu or Hebrew."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from . import docx, pptx, xlsx
from .ooxml import OfficeError

KINDS = {"docx", "pptx", "xlsx"}


def detect(data: bytes) -> str:
    z = __import__("engines.office.ooxml", fromlist=["open_package"]).open_package(data)
    names = set(z.namelist())
    if "word/document.xml" in names:
        return "docx"
    if "ppt/presentation.xml" in names:
        return "pptx"
    if "xl/workbook.xml" in names:
        return "xlsx"
    raise OfficeError("unknown_office_type")


def mirror(data: bytes, scope: str = "auto", lang: str = "ar-SA") -> tuple[bytes, str, dict[str, Any]]:
    kind = detect(data)
    if kind == "docx":
        out, st = docx.mirror(data, scope, lang)
        return out, kind, asdict(st)
    if kind == "pptx":
        out, sp = pptx.mirror(data)
        return out, kind, asdict(sp)
    out, sx = xlsx.mirror(data)
    return out, kind, asdict(sx)


__all__ = ["KINDS", "OfficeError", "detect", "mirror"]
