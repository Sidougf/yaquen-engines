"""Content rule gate: no bidi isolate controls (U+2066..U+2069) and no marker from tools/content_markers.b64 in any
tracked or staged file. The markers are stored base64-encoded so that the rule file itself contains none of them.

Exit 0 = clean. Prints file:line and the marker name only (never the matched text).
"""

from __future__ import annotations

import base64
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKERS = ROOT / "tools" / "content_markers.b64"
ISOLATES = re.compile("[\u2066-\u2069]")
SKIP_SUFFIX = {".ttf", ".otf", ".png", ".jpg", ".pdf", ".docx", ".pptx", ".xlsx", ".epub", ".zip", ".woff2", ".ico"}


def files() -> list[Path]:
    out = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True,
                         check=True).stdout.split("\n")
    return [ROOT / f for f in out if f and (ROOT / f).is_file()]


def main() -> int:
    markers = [(n, re.compile(rx)) for n, rx, _sample in json.loads(base64.b64decode(MARKERS.read_text()))]
    bad = 0
    for p in files():
        if p == MARKERS or p.suffix.lower() in SKIP_SUFFIX:
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        rel = p.relative_to(ROOT)
        for no, line in enumerate(text.splitlines(), 1):
            if ISOLATES.search(line):
                print(f"{rel}:{no}: bidi isolate control")
                bad += 1
            for name, rx in markers:
                if rx.search(line):
                    print(f"{rel}:{no}: marker {name}")
                    bad += 1
    print(f"content rule: {bad} finding(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
