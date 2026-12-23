"""Synthetic "translated but still left to right" files and their mirrored versions, for the owner's Word check.

python -m tools.make_samples   (writes ops/samples/)
"""

import io
from pathlib import Path

import docx
from docx.shared import Pt
from pptx import Presentation
from pptx.util import Inches

from engines.office import mirror

OUT = Path(__file__).resolve().parents[1] / "ops" / "samples"


def a_docx() -> bytes:
    d = docx.Document()
    d.styles["Normal"].font.size = Pt(12)
    d.sections[0].header.paragraphs[0].text = "تقرير سنوي 2026"
    d.add_heading("عقد خدمات الترجمة", level=1)
    d.add_paragraph("يبدأ العقد يوم 15/03/2026 وتبلغ قيمته 12,500.00 USD، ويشمل ملفات Word وExcel.")
    for t in ("ترجمة الملفات خلال 5 أيام", "مراجعة لغوية واحدة", "تسليم نسخة PDF"):
        d.add_paragraph(t, style="List Number")
    rows = [("البند", "الكمية", "السعر"), ("ترجمة", "120", "25.50 USD"), ("مراجعة", "40", "12.00 USD")]
    t = d.add_table(3, 3, style="Table Grid")
    for i, row in enumerate(rows):
        for j, cell in enumerate(row):
            t.cell(i, j).text = cell
    d.add_paragraph()
    d.add_paragraph("This English paragraph must stay left to right.")
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def a_pptx() -> bytes:
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = "نتائج سنة 2026"
    for i, text in enumerate(("الخطوة 1: الاستلام", "الخطوة 2: الترجمة", "الخطوة 3: التسليم")):
        box = s.shapes.add_shape(5, Inches(0.5 + 3 * i), Inches(2), Inches(2.7), Inches(1))
        box.text_frame.text = text
    t = s.shapes.add_table(2, 3, Inches(0.5), Inches(4), Inches(6), Inches(1)).table
    for j, (h, v) in enumerate((("البند", "ترجمة"), ("الكمية", "120"), ("السعر", "25.50 USD"))):
        t.cell(0, j).text, t.cell(1, j).text = h, v
    b = io.BytesIO()
    p.save(b)
    return b.getvalue()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for ext, data in (("docx", a_docx()), ("pptx", a_pptx())):
        (OUT / f"before.{ext}").write_bytes(data)
        (OUT / f"after.{ext}").write_bytes(mirror(data)[0])


if __name__ == "__main__":
    main()
