import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from yaquen_client import Client, YaquenError, verify_licence  # noqa: E402

from yq_platform import licence  # noqa: E402


def test_offline_licence():
    priv, pub = licence.new_keypair()
    n = int(time.time())
    tok = licence.issue(priv, {"lid": "L", "eng": "pdf", "plan": "pack", "sub": "s", "iat": n, "exp": n + 60})
    assert verify_licence(tok, pub)["eng"] == "pdf"
    with pytest.raises(YaquenError):
        verify_licence(tok, pub, now=n + 61)


@pytest.mark.skipif(not os.environ.get("YQ_TEST_URL"), reason="no live service")
def test_live():
    c = Client(os.environ["YQ_TEST_URL"], licence_key=os.environ["YQ_TEST_KEY"])
    assert c.wake()
    m = c.mask_text("Tél: +213 661 234 567")
    assert c.unmask_text(m["text"], m["vault"]) == "Tél: +213 661 234 567"
    out, rep = c.remediate_pdf(__import__("pdf_fixtures").broken_visual_pdf(), alt={"1:1": "x"})
    assert out[:5] == b"%PDF-" and rep["report"]["lang"] == "ar"
