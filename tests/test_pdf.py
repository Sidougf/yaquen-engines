import io
import os
import shutil
import subprocess
from pathlib import Path

import pikepdf
import pytest
from pdf_fixtures import broken_visual_pdf

from engines.pdf import PdfError, remediate
from engines.pdf.check import quick
from engines.pdf.exports import to_docx, to_epub

FIX = Path(__file__).parent / "fixtures" / "pdf"


def test_broken_visual_pdf_gets_logical_text_and_tags():
    out, rep, blocks = remediate(broken_visual_pdf(), alt={"1:1": "شعار"})
    texts = [b.text for b in blocks if b.kind != "Figure"]
    assert texts[0] == "عنوان التقرير"
    assert "بلغ عدد الطلبة 1250 طالبا في سنة 2026." in texts
    assert blocks[0].kind == "H1"
    assert rep.lang == "ar" and rep.figures == 1 and rep.figures_without_alt == 0
    pdf = pikepdf.open(io.BytesIO(out))
    assert pdf.Root.Lang == "ar"
    assert pdf.Root.ViewerPreferences.Direction == pikepdf.Name.R2L
    assert quick(out).failed == []


def test_missing_alt_is_reported():
    out, rep, _ = remediate(broken_visual_pdf())
    assert rep.figures_without_alt == 1 and "figures_without_alt_text" in rep.warnings
    assert "figures_have_alt_text" in quick(out).failed


def test_libreoffice_pdf_mixed_languages():
    out, rep, blocks = remediate((FIX / "lo_ltr_paragraphs.pdf").read_bytes())
    langs = [b.lang for b in blocks]
    assert langs == ["ar", "ar", "he", "fa"]
    assert "English" in blocks[1].text and "2026" in blocks[1].text


def test_not_a_pdf():
    with pytest.raises(PdfError):
        remediate(b"hello")


def test_exports():
    _, rep, blocks = remediate(broken_visual_pdf(with_image=False))
    import zipfile

    epub = zipfile.ZipFile(io.BytesIO(to_epub(blocks, rep.title, rep.lang)))
    assert epub.namelist()[0] == "mimetype"
    html = epub.read("OEBPS/content.xhtml").decode()
    assert 'dir="rtl"' in html and "عنوان التقرير" in html
    import docx

    d = docx.Document(io.BytesIO(to_docx(blocks, rep.title, rep.lang)))
    assert d.paragraphs[0].text == "عنوان التقرير"


VERAPDF = os.environ.get("VERAPDF_CMD")


@pytest.mark.skipif(not VERAPDF, reason="VERAPDF_CMD not set")
def test_verapdf_ua1_pass(tmp_path):
    out, _, _ = remediate(broken_visual_pdf(), alt={"1:1": "شعار"})
    p = tmp_path / "o.pdf"
    p.write_bytes(out)
    r = subprocess.run([*VERAPDF.split(), "--flavour", "ua1", "--format", "text", str(p)], capture_output=True, text=True)
    assert r.stdout.startswith("PASS"), r.stdout


@pytest.mark.skipif(not (os.environ.get("EPUBCHECK_CMD") and shutil.which("java")), reason="EPUBCHECK_CMD not set")
def test_epubcheck(tmp_path):
    _, rep, blocks = remediate(broken_visual_pdf(with_image=False))
    p = tmp_path / "o.epub"
    p.write_bytes(to_epub(blocks, rep.title, rep.lang))
    r = subprocess.run([*os.environ["EPUBCHECK_CMD"].split(), str(p)], capture_output=True, text=True)
    assert "0 errors" in r.stdout + r.stderr and "0 fatals" in r.stdout + r.stderr


def test_inline_image_becomes_figure():
    import pikepdf
    from pikepdf import Pdf

    src = broken_visual_pdf(with_image=False)
    pdf = Pdf.open(io.BytesIO(src))
    page = pdf.pages[0]
    inline = b"q 10 0 0 10 50 50 cm BI /W 1 /H 1 /BPC 8 /CS /G ID \x80 EI Q\n"
    page.obj.Contents = pdf.make_stream(page.obj.Contents.read_bytes() + b"\n" + inline)
    buf = io.BytesIO()
    pdf.save(buf)
    out, rep, _ = remediate(buf.getvalue(), alt={"1:1": "نقطة"})
    assert rep.figures == 1 and rep.figures_without_alt == 0
    assert pikepdf.open(io.BytesIO(out)).Root.MarkInfo.Marked
