"""Masking inside documents. DOCX is masked in place (runs keep their formatting); other types become masked text."""

from __future__ import annotations

import io

from lxml import etree

from engines.office.ooxml import W, open_package, q, rewrite

from .shield import Masked, mask, token_kind


def mask_docx(data: bytes, kinds: set[str] | None = None) -> tuple[bytes, Masked]:
    open_package(data)
    total = Masked("", {}, [])

    def select(name: str) -> bool:
        return name == "word/document.xml" or name.startswith(("word/header", "word/footer")) or name in (
            "word/footnotes.xml", "word/endnotes.xml", "word/comments.xml")

    def tf(_name: str, root: etree._Element) -> bool:
        changed = False
        for p in root.iter(q(W, "p")):
            ts = [t for t in p.iter(q(W, "t"))]
            if not ts:
                continue
            full = "".join(t.text or "" for t in ts)
            m = mask(full, kinds, total.mapping)
            if not m.findings:
                continue
            total.mapping.update(m.mapping)
            total.findings.extend(m.findings)
            # map each finding back onto the text nodes: the token goes where the value starts, the rest is cut
            bounds = []
            pos = 0
            for t in ts:
                bounds.append((pos, pos + len(t.text or "")))
                pos += len(t.text or "")
            new = [list(t.text or "") for t in ts]
            tokens = {(token_kind(k), v): k for k, v in m.mapping.items()}
            for f in sorted(m.findings, key=lambda f: f.start, reverse=True):
                tok = tokens[(f.kind, f.value)]
                first = True
                for k, (a, b) in enumerate(bounds):
                    s, e = max(a, f.start), min(b, f.end)
                    if s >= e:
                        continue
                    if first:
                        new[k][s - a : e - a] = list(tok)
                        first = False
                    else:
                        new[k][s - a : e - a] = []
            for t, chars in zip(ts, new, strict=True):
                t.text = "".join(chars)
                t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            changed = True
        return changed

    out, _ = rewrite(data, select, tf)
    return out, total


def extract_text(data: bytes, kind: str) -> str:
    """Plain text of a PDF, PPTX or XLSX for masking (layout is not kept)."""
    if kind == "pdf":
        from pdfminer.high_level import extract_text as pdf_text

        return str(pdf_text(io.BytesIO(data)))
    open_package(data)  # size guard before the libraries parse the parts
    if kind == "pptx":
        from pptx import Presentation

        prs = Presentation(io.BytesIO(data))
        lines: list[str] = []
        for slide in prs.slides:
            for sh in slide.shapes:
                if sh.has_text_frame:
                    lines.extend(p.text for p in sh.text_frame.paragraphs)
        return "\n".join(lines)
    if kind == "xlsx":
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        rows = []
        for ws in wb.worksheets:
            for row in ws.iter_rows(values_only=True):
                rows.append("\t".join("" if c is None else str(c) for c in row))
        return "\n".join(rows)
    raise ValueError("unsupported_type")
