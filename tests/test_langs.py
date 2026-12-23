"""Language detection and tagging: Arabic, Persian, Urdu, Hebrew, Spanish, Portuguese, French, English."""

import io
import re
import zipfile

import docx
import openpyxl
import pikepdf
import pytest
from fastapi.testclient import TestClient
from pptx import Presentation
from pptx.util import Emu
from reportlab.pdfgen import canvas
from test_api import cfg, session

from api.main import create_app
from engines import office
from engines.langs import detect_lang
from engines.pdf import remediate
from engines.pdf.exports import to_docx
from yq_platform.mail import OutboxMailer
from yq_platform.store import MemoryStore

ES = "El contrato de la empresa es para los clientes y sus datos."
PT = "O contrato da empresa não é para os clientes, mas para você."
FR = "Le contrat de la société est pour les clients et une équipe."
EN = "The contract of the company is for the clients."
AR = "هذا نص عربي في هذه الوثيقة"
FA = "این یک متن فارسی است که پیوست شده"
UR = "یہ اردو کا متن ہے اور ٹھیک ہے"
HE = "זה מסמך בעברית"


def a_doc(*paragraphs, table=True):
    d = docx.Document()
    for p in paragraphs:
        d.add_paragraph(p)
    if table:
        d.add_table(2, 2)
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def part(data, name="word/document.xml"):
    return zipfile.ZipFile(io.BytesIO(data)).read(name).decode()


def a_pdf(*lines):
    b = io.BytesIO()
    c = canvas.Canvas(b)
    for i, ln in enumerate(lines):
        c.drawString(72, 760 - 20 * i, ln)
    c.save()
    return b.getvalue()


@pytest.mark.parametrize(("text", "want"), [
    (ES, "es"), (PT, "pt"), (FR, "fr"), (EN, "en"), (AR, "ar"), (FA, "fa"), (UR, "ur"), (HE, "he"),
    ("Información técnica del año 2026", "es"), ("Relatório de gestão da informação", "pt"),
    ("تستخدم شركة گوگل هذه التقنية في جميع منتجاتها الجديدة ثم تنشر النتائج للجميع كل سنة في تقرير مفصل", "ar"),
])
def test_detects_language(text, want):
    assert detect_lang(text) == want


def test_uncertain_latin_text_takes_the_document_language():
    assert detect_lang("Total 5", default="es") == "es"
    assert detect_lang("Total 5", default="ar") == "en"


@pytest.mark.parametrize("text", [ES, PT, FR, EN])
def test_docx_without_rtl_text_is_not_mirrored_or_tagged(text):
    data = a_doc(text)
    assert office.mirror(data)[0] == data
    assert "bidiVisual" in part(office.mirror(data, scope="all")[0])  # the caller can still force it


def test_pptx_and_xlsx_without_rtl_text_are_not_mirrored():
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[6])
    s.shapes.add_textbox(Emu(0), Emu(0), Emu(900000), Emu(300000)).text_frame.text = ES
    b = io.BytesIO()
    p.save(b)
    assert office.mirror(b.getvalue())[0] == b.getvalue()
    wb = openpyxl.Workbook()
    wb.active["A1"] = EN
    b = io.BytesIO()
    wb.save(b)
    assert office.mirror(b.getvalue())[0] == b.getvalue()


@pytest.mark.parametrize(("text", "tag"), [(AR, "ar-SA"), (FA, "fa-IR"), (UR, "ur-PK"), (HE, "he-IL")])
def test_docx_runs_get_their_own_rtl_language(text, tag):
    assert re.findall(r'w:bidi="([a-z]{2}-[A-Z]{2})"', part(office.mirror(a_doc(text))[0])) == [tag]


@pytest.mark.parametrize(("text", "tag"), [(ES, "es-ES"), (PT, "pt-BR"), (FR, "fr-FR")])
def test_latin_paragraph_in_a_mixed_docx_gets_its_language(text, tag):
    data = a_doc(AR, text)  # the document's default is en-US
    out = office.mirror(data)[0]
    assert f'<w:lang w:val="{tag}"/>' in part(out)
    assert [p.text for p in docx.Document(io.BytesIO(out)).paragraphs] == [AR, text]
    assert office.mirror(out)[0] == out


def test_english_paragraph_under_an_english_default_is_left_alone():
    assert "w:val=\"en" not in part(office.mirror(a_doc(AR, EN))[0]).replace("w:eastAsia", "")


@pytest.mark.parametrize(("text", "want", "tag"), [(ES, "es", "es-ES"), (PT, "pt", "pt-BR"), (FR, "fr", "fr-FR"), (EN, "en", "en-US")])
def test_latin_pdf_and_its_docx_carry_the_right_language(text, want, tag):
    out, rep, blocks = remediate(a_pdf(text, "Total 5"))
    assert rep.lang == want
    assert str(pikepdf.open(io.BytesIO(out)).Root.Lang) == want
    assert {b.lang for b in blocks} == {want}
    d = to_docx(blocks, "t", rep.lang)
    assert "<w:bidi/>" not in part(d)
    assert f'w:val="{tag}"' in re.search(r"<w:lang [^>]*>", part(d, "word/styles.xml")).group(0)


def test_api_refuses_a_file_without_rtl_text_and_keeps_the_trial():
    out, st = OutboxMailer(), MemoryStore()
    c = TestClient(create_app(cfg(), st, out))
    r = c.post("/v1/office/mirror", files={"file": ("a.docx", a_doc(EN))}, headers={"X-Session": session(c, out)})
    assert (r.status_code, r.json()["error"]) == (422, "no_rtl_text")
    assert st.used("office") == 0
