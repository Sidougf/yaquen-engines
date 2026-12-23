"""ZPL II output for label printers: one ^GFA graphic field."""

from __future__ import annotations

from .escpos import pack_rows
from .raster import Bitmap


def label(bitmap: Bitmap, x: int = 0, y: int = 0) -> bytes:
    wb, data = pack_rows(bitmap)
    total = len(data)
    return f"^XA^FO{x},{y}^GFA,{total},{total},{wb},{data.hex().upper()}^FS^XZ".encode("ascii")
