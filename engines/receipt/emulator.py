"""Printer emulator for tests: decodes our ESC/POS raster stream and ZPL ^GFA labels back into bitmaps."""

from __future__ import annotations

import re

import numpy as np

from .raster import Bitmap


def _unpack(data: bytes, wb: int, rows: int, width: int | None) -> Bitmap:
    arr = np.frombuffer(data, dtype=np.uint8).reshape(rows, wb)
    bits = np.unpackbits(arr, axis=1)
    return bits[:, :width] if width else bits


def escpos_to_bitmap(stream: bytes, width: int | None = None) -> Bitmap:
    k = 0
    bands: list[Bitmap] = []
    while k < len(stream):
        if stream[k : k + 2] == b"\x1b@":
            k += 2
        elif stream[k : k + 4] == b"\x1dv0\x00":
            wb = stream[k + 4] | stream[k + 5] << 8
            rows = stream[k + 6] | stream[k + 7] << 8
            start = k + 8
            bands.append(_unpack(stream[start : start + wb * rows], wb, rows, width))
            k = start + wb * rows
        elif stream[k : k + 2] == b"\x1dV":
            k += 4
        elif stream[k] in (0x0A, 0x0D):
            k += 1
        else:
            raise ValueError(f"unknown command at {k}: {stream[k:k+4].hex()}")
    return np.vstack(bands)


def zpl_to_bitmap(label: bytes, width: int | None = None) -> Bitmap:
    m = re.search(rb"\^GFA,(\d+),(\d+),(\d+),([0-9A-F]+)\^FS", label)
    if not m:
        raise ValueError("no ^GFA field")
    total, wb = int(m.group(1)), int(m.group(3))
    data = bytes.fromhex(m.group(4).decode())
    assert len(data) == total
    return _unpack(data, wb, total // wb, width)
