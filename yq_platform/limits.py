"""Upload size cap: reads a multipart file in chunks and stops as soon as the cap is passed."""

from __future__ import annotations

from fastapi import HTTPException, UploadFile

CHUNK = 64 * 1024


async def read_capped(upload: UploadFile, max_bytes: int) -> bytes:
    buf = bytearray()
    while True:
        chunk = await upload.read(CHUNK)
        if not chunk:
            break
        buf += chunk
        if len(buf) > max_bytes:
            raise HTTPException(status_code=413, detail={"error": "too_large", "max_bytes": max_bytes})
    return bytes(buf)


def check_length_header(content_length: str | None, max_bytes: int) -> None:
    # multipart overhead is small; allow 64 KiB on top of the file cap for the form envelope
    if content_length and content_length.isdigit() and int(content_length) > max_bytes + 65536:
        raise HTTPException(status_code=413, detail={"error": "too_large", "max_bytes": max_bytes})
