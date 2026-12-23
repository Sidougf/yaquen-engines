"""PDF remediation for right-to-left documents.

1. Every page's content is re-marked: old marked content is removed; each text object (BT..ET) and each Form XObject
   becomes a marked-content sequence with an MCID; each image becomes a Figure; every path is an Artifact.
2. Text per MCID is read back (engines.pdf.text) and turned into logical order.
3. A new structure tree is built in reading order (top to bottom; right to left for RTL pages when blocks share a row):
   Document > H1/P/Figure, with /ActualText (the logical text: copy and screen readers no longer get reversed words),
   /Lang per element when it differs from the document language, /Alt slots for figures.
4. Catalog: /Lang, /MarkInfo, /ViewerPreferences (/Direction /R2L, /DisplayDocTitle), title, PDF/UA identifier in XMP;
   pages get /Tabs /S.
"""

from __future__ import annotations

import io
import statistics
from dataclasses import dataclass, field
from typing import Any

import pikepdf
from pikepdf import Array, Dictionary, Name, Operator, String

from engines.langs import RTL_LANGS, detect_lang, latin_lang

from .text import Line, PageText, extract, redo

PATH_OPS = {"m", "l", "c", "v", "y", "h", "re"}
PAINT_OPS = {"S", "s", "f", "F", "f*", "B", "B*", "b", "b*", "n", "sh"}
MC_OPS = {"BMC", "BDC", "EMC", "MP", "DP"}


class PdfError(ValueError):
    pass


@dataclass
class Report:
    pages: int = 0
    text_blocks: int = 0
    rtl_lines: int = 0
    figures: int = 0
    figures_without_alt: int = 0
    lang: str = ""
    title: str = ""
    warnings: list[str] = field(default_factory=list)


def _remark_page(pdf: pikepdf.Pdf, page: pikepdf.Page) -> tuple[int, list[tuple[int, str]]]:
    """Rewrite one page's content. Returns (number of MCIDs, [(mcid, "text"|"figure")])."""
    ops = pikepdf.parse_content_stream(page)
    out: list[Any] = []
    kinds: list[tuple[int, str]] = []
    mcid = 0
    in_text = False
    path: list[Any] = []
    xobjs = page.obj.get("/Resources", Dictionary()).get("/XObject", Dictionary())

    def bdc(tag: str, k: int) -> None:
        out.append(([Name(tag), Dictionary(MCID=k)], Operator("BDC")))

    for inst in ops:
        if isinstance(inst, pikepdf.ContentStreamInlineImage):  # BI..ID..EI: one figure
            bdc("/Figure", mcid)
            kinds.append((mcid, "figure"))
            mcid += 1
            out.append(inst)
            out.append(([], Operator("EMC")))
            continue
        operands, op = list(inst.operands), inst.operator
        name = str(op)
        if name in MC_OPS:
            continue  # old tagging is rebuilt from scratch
        if in_text:
            out.append((list(operands), op))
            if name == "ET":
                out.append(([], Operator("EMC")))
                in_text = False
            continue
        if name == "BT":
            bdc("/P", mcid)
            kinds.append((mcid, "text"))
            mcid += 1
            out.append((list(operands), op))
            in_text = True
            continue
        if name in PATH_OPS or (name in PAINT_OPS and path):
            path.append((list(operands), op))
            if name in PAINT_OPS:
                out.append(([Name("/Artifact")], Operator("BMC")))
                out.extend(path)
                out.append(([], Operator("EMC")))
                path = []
            continue
        if name == "sh":
            out.append(([Name("/Artifact")], Operator("BMC")))
            out.append((list(operands), op))
            out.append(([], Operator("EMC")))
            continue
        if name == "Do" and operands:
            xo = xobjs.get(str(operands[0]))
            sub = xo.get("/Subtype") if xo is not None else None
            if sub == Name.Image:
                bdc("/Figure", mcid)
                kinds.append((mcid, "figure"))
            else:
                bdc("/P", mcid)
                kinds.append((mcid, "text"))
            mcid += 1
            out.append((list(operands), op))
            out.append(([], Operator("EMC")))
            continue
        out.append((list(operands), op))
    if path:
        out.extend(path)
    page.obj.Contents = pdf.make_stream(pikepdf.unparse_content_stream(out))
    return mcid, kinds


@dataclass
class Block:
    page: int
    kind: str  # "H1", "P", "Figure"
    mcids: list[int]
    lines: list[Line]
    bbox: tuple[float, float, float, float]  # x0, y0, x1, y1
    text: str = ""
    rtl: bool = False
    lang: str = ""


def _blocks(page_no: int, pt: PageText, kinds: list[tuple[int, str]], body_size: float, page_rtl: bool) -> list[Block]:
    """Lines -> paragraphs (vertical proximity, same size); paragraphs that share an MCID are joined (an MCID can
    belong to one structure element only); figures come from image MCIDs."""
    lines = sorted(pt.lines, key=lambda ln: (-ln.top, -ln.right if ln.rtl else ln.left))
    paras: list[list[Line]] = []
    for ln in lines:
        if paras:
            prev = paras[-1][-1]
            gap = prev.bottom - ln.top
            overlap = min(prev.right, ln.right) - max(prev.left, ln.left)
            if -0.5 * ln.size <= gap < 0.9 * ln.size and abs(prev.size - ln.size) < 0.6 and overlap > 0:
                paras[-1].append(ln)
                continue
        paras.append([ln])
    # union paragraphs sharing an MCID
    owner: dict[int, int] = {}
    groups: list[list[Line] | None] = [list(p) for p in paras]
    for k, p in enumerate(paras):
        for ln in p:
            for m in ln.mcids:
                if m in owner and owner[m] != k:
                    j = owner[m]
                    while groups[j] is None:
                        j = next(o for o in range(len(groups)) if groups[o] is not None and any(
                            m in l2.mcids for l2 in groups[o] or []))
                    tgt = groups[j]
                    src = groups[k]
                    if tgt is not None and src is not None and tgt is not src:
                        tgt.extend(src)
                        groups[k] = None
                        for l2 in tgt:
                            for m2 in l2.mcids:
                                owner[m2] = j
                        k = j
                else:
                    owner[m] = k
    left_margin = min((ln.left for ln in pt.lines), default=0.0)
    right_margin = max((ln.right for ln in pt.lines), default=pt.width)
    hang_l = hang_r = 0
    for p in paras:
        last = p[-1]
        tol = 1.5 * last.size
        nl, nr = last.left - left_margin < tol, right_margin - last.right < tol
        hang_l += nl and not nr
        hang_r += nr and not nl
    page_vote = None if hang_l == hang_r else hang_r > hang_l
    blocks: list[Block] = []
    for g0 in groups:
        if not g0:
            continue
        g0.sort(key=lambda ln: -ln.top)
        rtl = _para_direction(g0, left_margin, right_margin, page_vote)
        g = [redo(ln, rtl) for ln in g0]
        mcids: list[int] = []
        for ln in g:
            for m in ln.mcids:
                if m not in mcids:
                    mcids.append(m)
        if not mcids:
            continue
        box = (min(ln.left for ln in g), min(ln.bottom for ln in g), max(ln.right for ln in g), max(ln.top for ln in g))
        size = max(ln.size for ln in g)
        bold = all(ln.bold for ln in g)
        heading = len(g) <= 3 and (size >= 1.35 * body_size or (size >= 1.12 * body_size and bold))
        kind = "H1" if heading else "P"
        b = Block(page_no, kind, mcids, g, box)
        b.text = " ".join(ln.text for ln in g)
        b.rtl = rtl
        blocks.append(b)
    used = {m for b in blocks for m in b.mcids}
    for mcid, kind in kinds:
        if kind == "figure" and mcid not in used:
            box = next((bx for m, bx in pt.images if m == mcid), (0.0, 0.0, 0.0, 0.0))
            blocks.append(Block(page_no, "Figure", [mcid], [], box))

    def key(b: Block) -> tuple[float, float]:
        row = round(-b.bbox[3] / 6.0)
        return (row, -b.bbox[2] if page_rtl else b.bbox[0])

    blocks.sort(key=key)
    return blocks


def _para_direction(lines: list[Line], left_margin: float, right_margin: float, page_vote: bool | None) -> bool:
    """RTL if the paragraph hangs from the right margin; LTR if it hangs from the left; else from its letters."""
    last = lines[-1]
    tol = 1.5 * last.size
    near_l = last.left - left_margin < tol
    near_r = right_margin - last.right < tol
    if near_r and not near_l:
        return True
    if near_l and not near_r:
        return False
    if near_l and near_r and page_vote is not None:
        return page_vote  # full-width (justified) paragraph: the page's other paragraphs decide
    return sum(ln.rtl for ln in lines) * 2 >= len(lines)


def remediate(data: bytes, title: str | None = None, alt: dict[str, str] | None = None, lang: str | None = None) -> tuple[bytes, Report, list[Block]]:
    """``alt``: {"<page>:<n>": "alt text"} for the n-th figure (1-based) of a page (1-based)."""
    alt = alt or {}
    try:
        pdf = pikepdf.open(io.BytesIO(data))
    except pikepdf.PdfError:
        raise PdfError("not_a_pdf") from None
    if pdf.is_encrypted:
        raise PdfError("encrypted")
    rep = Report(pages=len(pdf.pages))
    kinds_per_page = []
    for page in pdf.pages:
        _n, kinds = _remark_page(pdf, page)
        kinds_per_page.append(kinds)
    buf = io.BytesIO()
    pdf.save(buf)
    pages_text = extract(buf.getvalue())
    all_lines = [ln for pt in pages_text for ln in pt.lines]
    if not all_lines:
        raise PdfError("no_text_layer")  # scanned pages: OCR is not part of this engine
    body = statistics.median(ln.size for ln in all_lines)
    weights: dict[str, int] = {}
    latin = latin_lang("\n".join(ln.text for ln in all_lines if not ln.rtl)) or "en"
    for ln in all_lines:
        lg = detect_lang(ln.text, default=latin)
        weights[lg] = weights.get(lg, 0) + len(ln.text)
    doc_lang = lang or max(weights, key=lambda k: weights[k])
    doc_rtl = sum(ln.rtl for ln in all_lines) * 2 >= len(all_lines)
    rep.lang = doc_lang
    rep.rtl_lines = sum(ln.rtl for ln in all_lines)

    all_blocks: list[Block] = []
    for i, (pt, kinds) in enumerate(zip(pages_text, kinds_per_page, strict=True)):
        all_blocks += _blocks(i, pt, kinds, body, doc_rtl)

    # structure tree
    root = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot))
    doc_el = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Document, P=root, K=Array()))
    root.K = Array([doc_el])
    parent_arrays: dict[int, list[object]] = {}
    fig_count: dict[int, int] = {}
    for b in all_blocks:
        page = pdf.pages[b.page]
        el = Dictionary(Type=Name.StructElem, S=Name("/" + b.kind), P=doc_el, Pg=page.obj)
        el.K = Array([Dictionary(Type=Name.MCR, Pg=page.obj, MCID=m) for m in b.mcids])
        if b.kind == "Figure":
            fig_count[b.page] = fig_count.get(b.page, 0) + 1
            a = alt.get(f"{b.page + 1}:{fig_count[b.page]}", "")
            if a:
                el.Alt = String(a)
            else:
                rep.figures_without_alt += 1
            rep.figures += 1
        else:
            el.ActualText = String(b.text)
            b.lang = detect_lang(b.text, default=latin if doc_lang in RTL_LANGS else doc_lang)
            if b.lang != doc_lang:
                el.Lang = String(b.lang)
            rep.text_blocks += 1
        ind = pdf.make_indirect(el)
        doc_el.K.append(ind)
        arr = parent_arrays.setdefault(b.page, [])
        for m in b.mcids:
            while len(arr) <= m:
                arr.append(None)
            arr[m] = ind
    nums = Array()
    for i, page in enumerate(pdf.pages):
        page.obj.StructParents = i
        page.obj.Tabs = Name.S
        arr = parent_arrays.get(i, [])
        nums.append(i)
        nums.append(pdf.make_indirect(Array([x if x is not None else pikepdf.Object.parse(b"null") for x in arr])))
    root.ParentTree = pdf.make_indirect(Dictionary(Nums=nums))
    root.ParentTreeNextKey = len(pdf.pages)
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = Dictionary(Marked=True)
    pdf.Root.Lang = String(doc_lang)
    vp = pdf.Root.get("/ViewerPreferences", Dictionary())
    vp.DisplayDocTitle = True
    if doc_rtl:
        vp.Direction = Name.R2L
    pdf.Root.ViewerPreferences = vp

    first_heading = next((b.text for b in all_blocks if b.kind == "H1"), None)
    old = str(pdf.docinfo.get("/Title", "")).strip()
    if old.lower() in ("untitled", "document", "doc1", "microsoft word", "") or old.lower().endswith((".doc", ".docx", ".pdf")):
        old = ""
    doc_title = title or old or first_heading or (all_blocks[0].text[:80] if all_blocks else "")
    rep.title = doc_title
    pdf.docinfo["/Title"] = doc_title
    with pdf.open_metadata(set_pikepdf_as_editor=False) as meta:
        meta["dc:title"] = doc_title
        meta["dc:language"] = [doc_lang]
        meta.register_xml_namespace("http://www.aiim.org/pdfua/ns/id/", "pdfuaid")
        meta["{http://www.aiim.org/pdfua/ns/id/}part"] = "1"
    if rep.figures_without_alt:
        rep.warnings.append("figures_without_alt_text")
    out = io.BytesIO()
    pdf.save(out)
    return out.getvalue(), rep, all_blocks
