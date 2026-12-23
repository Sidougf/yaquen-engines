"""Accessible DOCX and EPUB 3 built from the remediated structure (headings, paragraphs, figures, languages)."""

from __future__ import annotations

import html
import io
import uuid
import zipfile
from datetime import datetime, timezone

from engines.langs import RTL_LANGS, TAGS

from .remediate import Block


def to_docx(blocks: list[Block], title: str, lang: str) -> bytes:
    import docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: F401  (alignment stays logical: start)
    from docx.oxml.ns import qn

    from engines.office import mirror

    d = docx.Document()
    d.core_properties.title = title
    d.core_properties.language = lang
    if lang not in RTL_LANGS:  # the template says en-US
        for el in d.styles.element.iter(qn("w:lang")):
            el.set(qn("w:val"), TAGS.get(lang, lang))
    for b in blocks:
        if b.kind == "Figure":
            d.add_paragraph("[figure]")
            continue
        if b.kind == "H1":
            d.add_heading(b.text, level=1)
        else:
            d.add_paragraph(b.text)
    buf = io.BytesIO()
    d.save(buf)
    out, _kind, _stats = mirror(buf.getvalue(), scope="auto")
    return out


def to_epub(blocks: list[Block], title: str, lang: str, alt: dict[int, str] | None = None) -> bytes:
    book_id = f"urn:uuid:{uuid.uuid4()}"
    rtl = lang in RTL_LANGS
    body: list[str] = []
    for b in blocks:
        t = html.escape(b.text)
        attrs = f' lang="{b.lang}" xml:lang="{b.lang}"' if b.lang and b.lang != lang else ""
        d = ' dir="rtl"' if b.rtl else ' dir="ltr"'
        if b.kind == "H1":
            body.append(f"<h1{attrs}{d}>{t}</h1>")
        elif b.kind == "P":
            body.append(f"<p{attrs}{d}>{t}</p>")
        else:
            body.append('<p role="note">[figure]</p>')
    page_dir = "rtl" if rtl else "ltr"
    chapter = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="{lang}" xml:lang="{lang}" dir="{page_dir}">
<head><meta charset="UTF-8"/><title>{html.escape(title)}</title></head>
<body>
<section epub:type="bodymatter">
{chr(10).join(body)}
</section>
</body>
</html>
"""
    nav = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="{lang}" xml:lang="{lang}" dir="{page_dir}">
<head><meta charset="UTF-8"/><title>{html.escape(title)}</title></head>
<body><nav epub:type="toc" id="toc"><ol><li><a href="content.xhtml">{html.escape(title)}</a></li></ol></nav></body>
</html>
"""
    modified = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    opf = f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid" xml:lang="{lang}" dir="{page_dir}">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:identifier id="bookid">{book_id}</dc:identifier>
<dc:title>{html.escape(title)}</dc:title>
<dc:language>{lang}</dc:language>
<meta property="dcterms:modified">{modified}</meta>
<meta property="schema:accessMode">textual</meta>
<meta property="schema:accessModeSufficient">textual</meta>
<meta property="schema:accessibilityFeature">structuralNavigation</meta>
<meta property="schema:accessibilityFeature">tableOfContents</meta>
<meta property="schema:accessibilityHazard">none</meta>
<meta property="schema:accessibilitySummary">Text converted from a PDF with its reading order, languages and headings.</meta>
</metadata>
<manifest>
<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
<item id="content" href="content.xhtml" media-type="application/xhtml+xml"/>
</manifest>
<spine page-progression-direction="{page_dir}"><itemref idref="content"/></spine>
</package>
"""
    container = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>
"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", container, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/content.opf", opf, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/nav.xhtml", nav, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/content.xhtml", chapter, compress_type=zipfile.ZIP_DEFLATED)
    return buf.getvalue()
