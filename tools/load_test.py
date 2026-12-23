"""Small load test against a running service: python tools/load_test.py http://127.0.0.1:8000 <licence key>

Sends N requests per engine with C at a time and prints p50/p95 latency and errors. No real document is used.
"""

from __future__ import annotations

import io
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

N, C = 60, 6


def payloads() -> dict[str, dict]:
    import docx

    d = docx.Document()
    for i in range(40):
        d.add_paragraph(f"فقرة رقم {i} مع English و {i * 7}")
    b = io.BytesIO()
    d.save(b)
    return {
        "office": {"url": "/v1/office/mirror", "files": {"file": ("a.docx", b.getvalue())}},
        "pii": {"url": "/v1/pii/mask", "json": {"text": "Tél: +213 661 234 567, a@b.dz. " * 50}},
        "receipt": {"url": "/v1/receipt/render", "json": {"items": [{"type": "text", "text": "شكرا لزيارتكم"}] * 15}},
    }


def main() -> None:
    base, key = sys.argv[1], sys.argv[2]
    client = httpx.Client(base_url=base, headers={"X-Licence-Key": key}, timeout=60, trust_env=False)
    for name, p in payloads().items():
        def one(_i: int, p: dict = p) -> tuple[float, int]:
            t = time.perf_counter()
            r = client.post(p["url"], files=p.get("files"), json=p.get("json"))
            return time.perf_counter() - t, r.status_code

        t0 = time.perf_counter()
        with ThreadPoolExecutor(C) as ex:
            res = list(ex.map(one, range(N)))
        lat = sorted(x for x, _ in res)
        errs = sum(1 for _, s in res if s != 200)
        print(f"{name:8s} n={N} conc={C} p50={statistics.median(lat)*1000:.0f}ms "
              f"p95={lat[int(0.95 * len(lat)) - 1]*1000:.0f}ms rps={N / (time.perf_counter() - t0):.1f} errors={errs}")


if __name__ == "__main__":
    main()
