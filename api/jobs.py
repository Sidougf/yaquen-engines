"""The engine work of each route, as plain functions that yq_platform.sandbox runs in a limited process.
They take and return bytes and dicts only."""

from __future__ import annotations

import io
from typing import Any

import pikepdf

from engines import office
from engines.office.ooxml import OfficeError
from engines.pdf import PdfError, remediate
from engines.pdf.check import CheckResult, quick
from engines.pdf.exports import to_docx, to_epub
from engines.pii import Masked, mask
from engines.pii.documents import extract_text, mask_docx
from yq_platform.sandbox import JobError


def office_mirror(data: bytes, scope: str, lang: str) -> tuple[bytes, str, dict[str, Any]]:
    try:
        if scope == "auto" and not office.has_rtl_text(data):
            raise JobError("no_rtl_text")  # not translated yet: say so instead of spending a trial file
        return office.mirror(data, scope, lang)
    except OfficeError as e:
        raise JobError(str(e)) from None


def pdf_remediate(data: bytes, output: str, title: str | None, alt: dict[str, str], max_pages: int) -> tuple[bytes, dict[str, Any], CheckResult | None]:
    try:
        with pikepdf.open(io.BytesIO(data)) as pdf:
            pages = len(pdf.pages)
        if max_pages and pages > max_pages:
            raise JobError("trial_too_many_pages")
        out, rep, blocks = remediate(data, title, alt)
        if output == "docx":
            return to_docx(blocks, rep.title, rep.lang), rep.__dict__, None
        if output == "epub":
            return to_epub(blocks, rep.title, rep.lang), rep.__dict__, None
        return out, rep.__dict__, quick(out)
    except PdfError as e:
        raise JobError(str(e)) from None
    except pikepdf.PdfError:
        raise JobError("unreadable_file") from None


def pdf_check(data: bytes) -> CheckResult:
    return quick(data)


def pii_mask_text(text: str, kinds: set[str] | None) -> Masked:
    return mask(text, kinds)


def pii_mask_file(data: bytes) -> tuple[bytes, str, Masked]:
    """(masked file, its extension, findings)"""
    if data[:5] == b"%PDF-":
        kind = "pdf"
    else:
        try:
            kind = office.detect(data)
        except OfficeError as e:
            if str(e) != "not_a_zip":
                raise JobError(str(e)) from None
            kind = "txt"
    if kind == "docx":
        out, m = mask_docx(data)
        return out, "docx", m
    try:
        text = data.decode("utf-8") if kind == "txt" else extract_text(data, kind)
    except UnicodeDecodeError:
        raise JobError("unsupported_type") from None
    m = mask(text)
    return m.text.encode("utf-8"), "txt", m
