"""ESC/POS output: raster image (GS v 0), native QR (GS ( k), code-page text (CP864), cut."""

from __future__ import annotations

import numpy as np

from .raster import Bitmap

ESC = b"\x1b"
GS = b"\x1d"
INIT = ESC + b"@"
CUT = GS + b"V\x42\x00"  # feed and partial cut
BAND = 256  # rows per GS v 0 block: small blocks keep printer buffers safe


def pack_rows(bitmap: Bitmap) -> tuple[int, bytes]:
    """Pack a 1-bit bitmap into bytes, MSB first, rows padded to whole bytes. Returns (bytes per row, data)."""
    h, w = bitmap.shape
    wb = (w + 7) // 8
    padded = np.zeros((h, wb * 8), dtype=np.uint8)
    padded[:, :w] = bitmap
    return wb, np.packbits(padded, axis=1).tobytes()


def raster(bitmap: Bitmap) -> bytes:
    out = bytearray()
    h = bitmap.shape[0]
    for top in range(0, h, BAND):
        band = bitmap[top : top + BAND]
        wb, data = pack_rows(band)
        rows = band.shape[0]
        out += GS + b"v0\x00" + bytes([wb & 0xFF, wb >> 8, rows & 0xFF, rows >> 8]) + data
    return bytes(out)


def qr_native(data: str, module: int = 4) -> bytes:
    """Printer-generated QR (model 2, error level M). Not every printer supports it; raster QR always works."""
    payload = data.encode("utf-8")
    n = len(payload) + 3

    def fn(cn: int, args: bytes) -> bytes:
        ln = len(args) + 2
        return GS + b"(k" + bytes([ln & 0xFF, ln >> 8, 0x31, cn]) + args

    return (
        fn(0x41, b"\x32\x00")
        + fn(0x43, bytes([module]))
        + fn(0x45, b"\x31")
        + GS + b"(k" + bytes([n & 0xFF, n >> 8, 0x31, 0x50, 0x30]) + payload
        + fn(0x51, b"\x30")
    )


def document(bitmap: Bitmap, cut: bool = True) -> bytes:
    return INIT + raster(bitmap) + (b"\n\n\n" + CUT if cut else b"")
