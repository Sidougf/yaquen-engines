"""OOXML package helpers: read parts, write back only the parts that changed, keep every other part byte for byte."""

from __future__ import annotations

import io
import unicodedata
import zipfile
from collections.abc import Callable, Iterable

from lxml import etree

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"

MAX_PARTS = 5000
MAX_UNCOMPRESSED = 50 * 1024 * 1024  # zip bomb guard; zipfile never yields more than the size a part declares
MAX_MARKUP = 1_500_000  # tags and attributes over all XML parts: a parsed tree takes far more memory than its text


class OfficeError(ValueError):
    pass


def q(ns: str, tag: str) -> str:
    return f"{{{ns}}}{tag}"


def strong_dir(text: str) -> str | None:
    """'R' if the text holds a right-to-left letter, 'L' if it holds only left-to-right letters, None if neither."""
    has_l = False
    for ch in text:
        b = unicodedata.bidirectional(ch)
        if b in ("R", "AL"):
            return "R"
        if b == "L" and ch.isalpha():
            has_l = True
    return "L" if has_l else None


def parse(data: bytes) -> etree._Element:
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, remove_blank_text=False)
    return etree.fromstring(data, parser)


def serialize(root: etree._Element) -> bytes:
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def open_package(data: bytes) -> zipfile.ZipFile:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise OfficeError("not_a_zip") from None
    infos = z.infolist()
    if len(infos) > MAX_PARTS or sum(i.file_size for i in infos) > MAX_UNCOMPRESSED:
        raise OfficeError("package_too_large")
    if "[Content_Types].xml" not in z.namelist():
        raise OfficeError("not_ooxml")
    markup = 0
    for i in infos:
        if not i.filename.lower().endswith((".xml", ".rels", ".vml")):
            continue
        with z.open(i) as f:
            while chunk := f.read(1 << 20):
                markup += chunk.count(b"<") + chunk.count(b"=")
                if markup > MAX_MARKUP:
                    raise OfficeError("package_too_large")
    return z


def rewrite(
    data: bytes,
    select: Callable[[str], bool],
    transform: Callable[[str, etree._Element], bool],
) -> tuple[bytes, list[str]]:
    """Apply ``transform`` to every selected XML part. Returns (new package, changed part names).
    If no part changed, the input bytes are returned unchanged."""
    z = open_package(data)
    changed: dict[str, bytes] = {}
    for name in z.namelist():
        if not select(name):
            continue
        root = parse(z.read(name))
        if transform(name, root):
            changed[name] = serialize(root)
    if not changed:
        return data, []
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as dst:
        for info in z.infolist():
            if info.filename in changed:
                ni = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                ni.compress_type = zipfile.ZIP_DEFLATED
                ni.external_attr = info.external_attr
                dst.writestr(ni, changed[info.filename])
            else:
                dst.writestr(info, z.read(info.filename))
    return out.getvalue(), sorted(changed)


def insert_ordered(parent: etree._Element, child: etree._Element, order: Iterable[str]) -> None:
    """Insert ``child`` into ``parent`` at the position the schema sequence ``order`` (local names) requires."""
    order = list(order)
    name = etree.QName(child).localname
    idx = order.index(name)
    later = set(order[idx + 1 :])
    for k, existing in enumerate(parent):
        if not isinstance(existing.tag, str):
            continue
        if etree.QName(existing).localname in later:
            parent.insert(k, child)
            return
    parent.append(child)
