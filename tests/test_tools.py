import base64
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_every_content_marker_catches_its_sample():
    markers = json.loads(base64.b64decode((ROOT / "tools" / "content_markers.b64").read_text()))
    assert len(markers) >= 10
    for name, rx, sample in markers:
        assert re.search(rx, sample), name


def test_licence_gate_sees_packages():
    import subprocess
    import sys

    raw = subprocess.run([sys.executable, "-m", "piplicenses", "--format=json"], capture_output=True, text=True).stdout
    names = {p["Name"] for p in json.loads(raw)}
    assert {"pikepdf", "fastapi", "uharfbuzz"} <= names
