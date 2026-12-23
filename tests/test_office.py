import io
import zipfile

import docx
import openpyxl
import pytest
from lxml import etree
from pptx import Presentation
from pptx.util import Emu

from engines.office import detect, mirror
from engines.office.ooxml import OfficeError

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def make_docx():
    d = docx.Document()
    d.add_paragraph("هذا نص عربي مع English و 2026")
    d.add_paragraph("Only English here")
    d.add_paragraph("")
    t = d.add_table(rows=1, cols=2)
    t.cell(0, 0).text = "أ"
    t.cell(0, 1).text = "ب"
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def doc_xml(data):
    return etree.fromstring(zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml"))


def test_docx_bidi_paragraphs_runs_tables_sections():
    out, kind, stats = mirror(make_docx())
    assert kind == "docx"
    root = doc_xml(out)
    ps = root.findall(f".//{W}body/{W}p")
    assert ps[0].find(f"{W}pPr/{W}bidi") is not None
    assert ps[1].find(f"{W}pPr/{W}bidi") is None  # LTR-only paragraph kept
    assert root.find(f".//{W}tblPr/{W}bidiVisual") is not None
    assert root.find(f".//{W}sectPr/{W}bidi") is not None
    run = ps[0].find(f"{W}r")
    assert run.find(f"{W}rPr/{W}rtl") is not None
    assert stats["paragraphs"] >= 1


def test_docx_text_unchanged():
    src = make_docx()
    out, _, _ = mirror(src)
    a = [p.text for p in docx.Document(io.BytesIO(src)).paragraphs]
    b = [p.text for p in docx.Document(io.BytesIO(out)).paragraphs]
    assert a == b


def test_docx_second_pass_byte_identical():
    once, _, _ = mirror(make_docx())
    twice, _, _ = mirror(once)
    assert once == twice


def test_pptx_shape_mirrored():
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    tb = s.shapes.add_textbox(Emu(100000), Emu(100000), Emu(2000000), Emu(500000))
    tb.text_frame.text = "مرحبا"
    buf = io.BytesIO()
    prs.save(buf)
    out, kind, _ = mirror(buf.getvalue())
    assert kind == "pptx"
    sh = Presentation(io.BytesIO(out)).slides[0].shapes[0]
    assert sh.left == prs.slide_width - 100000 - 2000000
    p = sh.text_frame.paragraphs[0]._p
    assert p.find("{http://schemas.openxmlformats.org/drawingml/2006/main}pPr").get("rtl") == "1"


def test_xlsx_sheet_right_to_left_cells_untouched():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "الاسم"
    ws["B1"] = "=SUM(1,2)"
    buf = io.BytesIO()
    wb.save(buf)
    out, kind, _ = mirror(buf.getvalue())
    ws2 = openpyxl.load_workbook(io.BytesIO(out)).active
    assert kind == "xlsx" and ws2.sheet_view.rightToLeft
    assert ws2["A1"].value == "الاسم" and ws2["B1"].value == "=SUM(1,2)"


def test_rejects_non_office():
    with pytest.raises(OfficeError):
        detect(b"not a zip")


def test_zip_bomb_guard():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for i in range(5001):
            z.writestr(f"x/{i}", "")
    with pytest.raises(OfficeError):
        detect(buf.getvalue())


def test_pptx_keeps_inherited_centring():
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "عنوان في الوسط"  # centred by the slide master only
    box = s.shapes.add_shape(1, Emu(0), Emu(0), Emu(900000), Emu(300000))
    box.text_frame.text = "نص"  # python-pptx leaves the paragraph without alignment: left by default
    for level in ("ctr", "l", "r"):
        tb = s.shapes.add_textbox(Emu(0), Emu(0), Emu(900000), Emu(300000))
        tb.text_frame.text = "نص"
        body = tb._element.txBody
        A = "http://schemas.openxmlformats.org/drawingml/2006/main"
        lst = body.find(f"{{{A}}}lstStyle")
        if lst is None:
            lst = etree.Element(f"{{{A}}}lstStyle")
            body.insert(1, lst)
        etree.SubElement(lst, f"{{{A}}}lvl1pPr").set("algn", level)
    body_slide = prs.slides.add_slide(prs.slide_layouts[1])
    body_slide.placeholders[1].text = "نص القائمة"  # left by the master's body style
    sub = prs.slides.add_slide(prs.slide_layouts[0])
    sub.placeholders[1].text = "عنوان فرعي"  # centred by the layout's placeholder
    buf = io.BytesIO()
    prs.save(buf)
    out = Presentation(io.BytesIO(mirror(buf.getvalue())[0]))

    def algn(shape):
        return shape.text_frame.paragraphs[0]._p.pPr.get("algn")

    first = list(out.slides[0].shapes)
    assert [algn(x) for x in first] == [None, "r", None, "r", "l"]
    assert all(x.text_frame.paragraphs[0]._p.pPr.get("rtl") == "1" for x in first)
    assert algn(out.slides[1].placeholders[1]) == "r"
    assert algn(out.slides[2].placeholders[1]) is None
