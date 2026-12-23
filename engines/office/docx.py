"""DOCX mirroring after translation into an RTL language.

What changes (and only this):
- paragraphs: <w:bidi/> (paragraph direction right to left) on paragraphs that hold an RTL letter, or no letter at all;
  paragraphs whose letters are all left to right (code, English quotations) keep their direction unless scope="all".
  Word reads w:jc and w:ind of a bidi paragraph as start/end, so alignment and indents mirror without being rewritten.
- runs: <w:rtl/> and w:lang/@w:bidi only on runs that hold an RTL letter. Runs of digits, Latin text and symbols are
  never marked (a digit run marked rtl changes how Word orders the number's punctuation).
- language: right-to-left runs without one get their detected language (ar, fa, ur, he); a left-to-right paragraph that
  is clearly Spanish, Portuguese, French or English gets it when the document's default is another language.
- tables: <w:bidiVisual/> (columns right to left).
- sections: <w:bidi/> (page layout, columns and page numbers right to left).
- floating drawings: horizontal position mirrored inside the page or margin box (x' = width - x - cx).
- Office Math (m:oMath) is never touched.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from lxml import etree

from engines.langs import TAGS, latin_lang, rtl_lang

from .ooxml import WP, M, W, insert_ordered, q, rewrite, strong_dir

PPR_ORDER = (
    "pStyle keepNext keepLines pageBreakBefore framePr widowControl numPr suppressLineNumbers pBdr shd tabs "
    "suppressAutoHyphens kinsoku wordWrap overflowPunct topLinePunct autoSpaceDE autoSpaceDN bidi adjustRightInd "
    "snapToGrid spacing ind contextualSpacing mirrorIndents suppressOverlap jc textDirection textAlignment "
    "textboxTightWrap outlineLvl divId cnfStyle rPr sectPr pPrChange"
).split()
RPR_ORDER = (
    "rStyle rFonts b bCs i iCs caps smallCaps strike dstrike outline shadow emboss imprint noProof snapToGrid vanish "
    "webHidden color spacing w kern position sz szCs highlight u effect bdr shd fitText vertAlign rtl cs em lang "
    "eastAsianLayout specVanish oMath"
).split()
TBLPR_ORDER = (
    "tblStyle tblpPr tblOverlap bidiVisual tblStyleRowBandSize tblStyleColBandSize tblW jc tblCellSpacing tblInd "
    "tblBorders shd tblLayout tblCellMar tblLook tblCaption tblDescription tblPrChange"
).split()
SECTPR_ORDER = (
    "headerReference footerReference footnotePr endnotePr type pgSz pgMar paperSrc pgBorders lnNumType pgNumType "
    "cols formProt vAlign noEndnote titlePg textDirection bidi rtlGutter docGrid printerSettings sectPrChange"
).split()

PARTS = ("word/document.xml", "word/footnotes.xml", "word/endnotes.xml", "word/comments.xml")
EMU_PER_TWIP = 635


@dataclass
class Stats:
    paragraphs: int = 0
    runs: int = 0
    tables: int = 0
    sections: int = 0
    drawings: int = 0
    kept_ltr_paragraphs: int = 0
    languages: int = 0
    parts: list[str] = field(default_factory=list)


def _select(name: str) -> bool:
    return name in PARTS or (name.startswith("word/header") or name.startswith("word/footer")) and name.endswith(".xml")


def _in_math(el: etree._Element) -> bool:
    for anc in el.iterancestors():
        if anc.tag in (q(M, "oMath"), q(M, "oMathPara")):
            return True
    return False


def _child(parent: etree._Element, tag: str, order: tuple[str, ...] | list[str], first: bool = False) -> etree._Element:
    el = parent.find(q(W, tag))
    if el is None:
        el = etree.Element(q(W, tag))
        if first:
            parent.insert(0, el)
        else:
            insert_ordered(parent, el, order)
    return el


def _flag(parent: etree._Element, tag: str, order: list[str]) -> bool:
    el = parent.find(q(W, tag))
    if el is not None:
        val = el.get(q(W, "val"))
        if val in (None, "1", "true", "on"):
            return False
        el.set(q(W, "val"), "1")
        return True
    insert_ordered(parent, etree.Element(q(W, tag)), order)
    return True


def _para_text(p: etree._Element) -> str:
    return "".join(t.text or "" for t in p.iter(q(W, "t")) if not _in_math(t))


def mirror_part(root: etree._Element, stats: Stats, scope: str, lang: str, page: tuple[int, int, int], base: str = "") -> bool:
    changed = False
    arabic = rtl_lang("".join(_para_text(p) for p in root.iter(q(W, "p")))) if lang == "auto" else ""
    for p in root.iter(q(W, "p")):
        if _in_math(p):
            continue
        d = strong_dir(_para_text(p))
        if d == "L" and scope != "all":
            stats.kept_ltr_paragraphs += 1
            changed |= _tag_latin(p, base, stats)
            continue
        ppr = p.find(q(W, "pPr"))
        if ppr is None:
            ppr = etree.Element(q(W, "pPr"))
            p.insert(0, ppr)
        if _flag(ppr, "bidi", PPR_ORDER):
            stats.paragraphs += 1
            changed = True
    for r in root.iter(q(W, "r")):
        if _in_math(r):
            continue
        text = "".join(t.text or "" for t in r.iter(q(W, "t")))
        if strong_dir(text) != "R":
            continue
        rpr = r.find(q(W, "rPr"))
        if rpr is None:
            rpr = etree.Element(q(W, "rPr"))
            r.insert(0, rpr)
        did = _flag(rpr, "rtl", RPR_ORDER)
        lg = rpr.find(q(W, "lang"))
        if lg is None:
            lg = etree.Element(q(W, "lang"))
            insert_ordered(rpr, lg, RPR_ORDER)
        if lg.get(q(W, "bidi")) is None:
            own = lang if lang != "auto" else TAGS["he" if _is_hebrew(text) else arabic if arabic != "he" else "ar"]
            lg.set(q(W, "bidi"), own)
            did = True
        if did:
            stats.runs += 1
            changed = True
    for tbl in root.iter(q(W, "tbl")):
        tblpr = tbl.find(q(W, "tblPr"))
        if tblpr is None:
            tblpr = etree.Element(q(W, "tblPr"))
            tbl.insert(0, tblpr)
        if _flag(tblpr, "bidiVisual", TBLPR_ORDER):
            stats.tables += 1
            changed = True
    for sp in root.iter(q(W, "sectPr")):
        if _flag(sp, "bidi", SECTPR_ORDER):
            stats.sections += 1
            changed = True
    for anchor in root.iter(q(WP, "anchor")):
        if _mirror_anchor(anchor, page):
            stats.drawings += 1
            changed = True
    return changed


def _is_hebrew(text: str) -> bool:
    return rtl_lang(text) == "he"


def _tag_latin(p: etree._Element, base: str, stats: Stats) -> bool:
    """Proofing language of a left-to-right paragraph, on runs that name none. Never replaces one that is there."""
    found = latin_lang(_para_text(p))
    if not found or found == base:
        return False
    did = False
    for r in p.iter(q(W, "r")):
        if _in_math(r) or r.find(q(W, "t")) is None:
            continue
        rpr = r.find(q(W, "rPr"))
        if rpr is None:
            rpr = etree.Element(q(W, "rPr"))
            r.insert(0, rpr)
        lg = rpr.find(q(W, "lang"))
        if lg is None:
            lg = etree.Element(q(W, "lang"))
            insert_ordered(rpr, lg, RPR_ORDER)
        if lg.get(q(W, "val")) is None:
            lg.set(q(W, "val"), TAGS[found])
            stats.languages += 1
            did = True
    return did


def _base_lang(styles: bytes) -> str:
    """The document's default language, as two letters."""
    from .ooxml import parse

    for lg in parse(styles).iterfind(f"{q(W, 'docDefaults')}//{q(W, 'lang')}"):
        return (lg.get(q(W, "val")) or "")[:2].lower()
    return ""


def _mirror_anchor(anchor: etree._Element, page: tuple[int, int, int]) -> bool:
    pos = anchor.find(q(WP, "positionH"))
    ext = anchor.find(q(WP, "extent"))
    if pos is None:
        return False
    align = pos.find(q(WP, "align"))
    if align is not None:
        swap = {"left": "right", "right": "left", "inside": "outside", "outside": "inside"}
        if align.text in swap:
            align.text = swap[align.text]
            return True
        return False
    off = pos.find(q(WP, "posOffset"))
    if off is None or ext is None or not (off.text or "").lstrip("-").isdigit():
        return False
    rel = pos.get("relativeFrom")
    width_emu, left_m, right_m = (v * EMU_PER_TWIP for v in page)
    if rel == "page":
        box = width_emu
    elif rel in ("margin", "column"):
        box = width_emu - left_m - right_m
    else:
        return False
    cx = int(ext.get("cx", "0"))
    off.text = str(int(box - int(off.text or "0") - cx))
    return True


def _page(root: etree._Element) -> tuple[int, int, int]:
    sects = list(root.iter(q(W, "sectPr")))
    sp = sects[-1] if sects else None
    width, left, right = 11906, 1440, 1440  # A4 defaults in twips
    if sp is not None:
        sz = sp.find(q(W, "pgSz"))
        mar = sp.find(q(W, "pgMar"))
        if sz is not None and (sz.get(q(W, "w")) or "").isdigit():
            width = int(sz.get(q(W, "w")) or width)
        if mar is not None:
            left = int(mar.get(q(W, "left")) or left) if (mar.get(q(W, "left")) or "").isdigit() else left
            right = int(mar.get(q(W, "right")) or right) if (mar.get(q(W, "right")) or "").isdigit() else right
    return width, left, right


def mirror(data: bytes, scope: str = "auto", lang: str = "auto") -> tuple[bytes, Stats]:
    stats = Stats()
    page = (11906, 1440, 1440)

    from .ooxml import open_package, parse

    z = open_package(data)
    if "word/document.xml" not in z.namelist():
        from .ooxml import OfficeError

        raise OfficeError("not_docx")
    page = _page(parse(z.read("word/document.xml")))
    base = _base_lang(z.read("word/styles.xml")) if "word/styles.xml" in z.namelist() else ""

    def tf(_name: str, root: etree._Element) -> bool:
        return mirror_part(root, stats, scope, lang, page, base)

    out, parts = rewrite(data, _select, tf)
    stats.parts = parts
    return out, stats
