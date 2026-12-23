"""Accessibility checks of a PDF: our quick checks (always), and veraPDF PDF/UA-1 when VERAPDF_CMD is set.

veraPDF (MPL-2.0 option of its dual licence) runs as a separate process, never linked into this service.
"""

from __future__ import annotations

import io
import os
import shlex
import subprocess
import tempfile
from dataclasses import dataclass, field
from typing import Any

import pikepdf


@dataclass
class CheckResult:
    passed: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    verapdf: str = "not_run"  # "pass", "fail", "not_run", "error"

    @property
    def ok(self) -> bool:
        return not self.failed and self.verapdf in ("pass", "not_run")


def quick(data: bytes) -> CheckResult:
    r = CheckResult()
    pdf = pikepdf.open(io.BytesIO(data))
    root: Any = pdf.Root

    def check(name: str, cond: bool) -> None:
        (r.passed if cond else r.failed).append(name)

    check("tagged", bool(root.get("/MarkInfo", {}).get("/Marked", False)))
    check("structure_tree", "/StructTreeRoot" in root)
    check("document_language", bool(str(root.get("/Lang", "")).strip()))
    title = str(pdf.docinfo.get("/Title", "")).strip()
    check("title", bool(title))
    check("display_doc_title", bool(root.get("/ViewerPreferences", {}).get("/DisplayDocTitle", False)))
    check("tab_order_structure", all(p.obj.get("/Tabs") == pikepdf.Name.S for p in pdf.pages))
    figs_ok = True
    if "/StructTreeRoot" in root:
        stack = [root.StructTreeRoot]
        seen = 0
        while stack and seen < 100000:
            el = stack.pop()
            seen += 1
            if isinstance(el, pikepdf.Dictionary):
                if el.get("/S") == pikepdf.Name.Figure and not str(el.get("/Alt", "")).strip():
                    figs_ok = False
                k = el.get("/K")
                if isinstance(k, pikepdf.Array):
                    stack.extend(k)
                elif isinstance(k, pikepdf.Dictionary):
                    stack.append(k)
    check("figures_have_alt_text", figs_ok)
    fonts_ok = True
    for page in pdf.pages:
        fonts: Any = page.obj.get("/Resources", pikepdf.Dictionary()).get("/Font", pikepdf.Dictionary())
        used: set[str] = set()
        cur = ""
        for inst in pikepdf.parse_content_stream(page):  # a font counts once it draws a glyph
            if isinstance(inst, pikepdf.ContentStreamInlineImage):
                continue
            ops, name = inst.operands, str(inst.operator)
            if name == "Tf" and ops:
                cur = str(ops[0])
            elif name in ("Tj", "TJ", "'", '"') and cur:
                used.add(cur)
        for _n, f in fonts.items():
            if str(_n) not in used:
                continue
            desc = f.get("/FontDescriptor")
            if f.get("/Subtype") == pikepdf.Name.Type0:
                df = f.get("/DescendantFonts")
                desc = df[0].get("/FontDescriptor") if df else None
            if f.get("/Subtype") == pikepdf.Name.Type3:
                continue
            if desc is None or not any(k in desc for k in ("/FontFile", "/FontFile2", "/FontFile3")):
                fonts_ok = False
    check("fonts_embedded", fonts_ok)
    return r


def verapdf(data: bytes, result: CheckResult) -> CheckResult:
    cmd = os.environ.get("VERAPDF_CMD", "")
    if not cmd:
        return result
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(data)
        f.flush()
        try:
            out = subprocess.run(  # noqa: S603 (command set by the operator, file path is ours)
                [*shlex.split(cmd), "--flavour", "ua1", "--format", "text", f.name],
                capture_output=True, text=True, timeout=180, check=False,
            ).stdout
        except (OSError, subprocess.TimeoutExpired):
            result.verapdf = "error"
            return result
    result.verapdf = "pass" if out.startswith("PASS") else "fail" if out.startswith("FAIL") else "error"
    return result
