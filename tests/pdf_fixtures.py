"""Synthetic PDFs for tests (no real document, no personal data).

broken_visual_pdf(): what many older generators produce for Arabic: no tags, presentation forms, glyphs written in
visual order (copying the text gives reversed words), right-aligned lines, one image without alt text.
"""

from __future__ import annotations

import io
import pathlib

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from engines.bidi import uax9
from engines.receipt.codepage import shape_forms

FONT = pathlib.Path(__file__).resolve().parents[1] / "engines" / "receipt" / "fonts" / "NotoNaskhArabic-Regular.ttf"

LINES = [
    ("عنوان التقرير", 20),
    ("بلغ عدد الطلبة 1250 طالبا في سنة 2026.", 12),
    ("نشكر جميع المشاركين في هذا العمل.", 12),
]


def visual(text: str) -> str:
    return uax9.reorder_mirrored(shape_forms(text), uax9.RTL)


def broken_visual_pdf(with_image: bool = True) -> bytes:
    pdfmetrics.registerFont(TTFont("Naskh", str(FONT)))
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, pageCompression=0)
    w, h = A4
    y = h - 72
    for text, size in LINES:
        c.setFont("Naskh", size)
        c.drawRightString(w - 72, y, visual(text))
        y -= size * 2
    if with_image:
        from PIL import Image

        img = Image.new("RGB", (40, 20), (200, 30, 30))
        from reportlab.lib.utils import ImageReader

        c.drawImage(ImageReader(img), w - 200, y - 60, 80, 40)
    c.showPage()
    c.save()
    return buf.getvalue()
