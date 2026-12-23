"""Licence gate: every installed runtime package must have an allowed licence (no GPL, LGPL or AGPL).

Uses pip-licenses. Packages whose metadata is unclear are listed in KNOWN with the licence checked by hand and the
source in ops/RESEARCH.md.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALLOWED = ("MIT", "BSD", "Apache", "MPL", "ISC", "PSF", "Python Software Foundation", "Unlicense", "Zlib", "HPND",
           "MIT-CMU", "CC0", "OFL")
FORBIDDEN = ("GPL", "AGPL", "LGPL", "Affero", "SSPL", "Commons Clause")
# Checked by hand (metadata missing or misleading):
KNOWN = {
    "pikepdf": "MPL-2.0",
    "uharfbuzz": "Apache-2.0",
    "pdfminer.six": "MIT",
    "reportlab": "BSD",
    "pillow": "MIT-CMU",
    "python-docx": "MIT",
    "python-pptx": "MIT",
    "openpyxl": "MIT",
    "et_xmlfile": "MIT",
    "qrcode": "BSD",
    "lxml": "BSD",
    "numpy": "BSD",
    "cryptography": "Apache-2.0 OR BSD-3-Clause",
    "typing_extensions": "PSF-2.0",
    "certifi": "MPL-2.0",
}
DEV_ONLY = {"pip-licenses", "pip_audit", "pip-audit", "pytest", "ruff", "mypy", "httpx", "httpcore", "pip-api",
            "pip_api", "pip-requirements-parser", "cyclonedx-python-lib", "license-expression", "boolean.py"}


def main() -> int:
    raw = subprocess.run([sys.executable, "-m", "piplicenses", "--format=json", "--with-system"], capture_output=True,
                         text=True, check=True).stdout
    bad = 0
    req = {ln.split("==")[0].strip().lower() for ln in (ROOT / "requirements.txt").read_text().splitlines()
           if ln and not ln.startswith("#")}
    for pkg in json.loads(raw):
        name, lic = pkg["Name"], pkg["License"]
        lic = KNOWN.get(name, lic)
        if name in DEV_ONLY:
            continue
        forbidden = any(f.lower() in lic.lower() for f in FORBIDDEN) and "OR" not in lic
        allowed = any(a.lower() in lic.lower() for a in ALLOWED)
        if forbidden or not allowed:
            flag = "RUNTIME" if name.lower() in req else "transitive"
            print(f"{flag}: {name} {pkg['Version']}: {lic}")
            bad += 1
    print(f"licence check: {bad} problem(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
