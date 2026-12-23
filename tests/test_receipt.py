from datetime import datetime, timezone

import numpy as np
import pytest

from engines.bidi import uax9
from engines.receipt import QR, Pair, Receipt, Rule, Text, codepage, escpos, layout, render, zatca, zpl
from engines.receipt.emulator import escpos_to_bitmap, zpl_to_bitmap


def sample():
    return Receipt([
        Text("متجر الأمل", 32, "center", True),
        Text("فاتورة ضريبية مبسطة", 22, "center"),
        Rule(),
        Pair("قهوة (2)", "12.00 ر.س"),
        Pair("כריך", "₪ 25"),
        Pair("نان و پنیر", "۱۲۰٬۰۰۰ ریال"),
        QR("hello"),
    ], width=576)


def test_shaping_joins_arabic_letters():
    joined = layout.shape("بيت", 24, uax9.RTL)
    apart = [layout.shape(c, 24, uax9.RTL) for c in "بيت"]
    # contextual forms are narrower than isolated ones: the joined word is shorter than its letters side by side
    assert joined.width < sum(s.width for s in apart)
    assert joined.rtl


def test_render_and_escpos_roundtrip():
    bm = render(sample())
    assert bm.shape[1] == 576 and bm.shape[0] > 100 and bm.any()
    data = escpos.document(bm)
    assert data.startswith(b"\x1b@") and b"\x1dv0" in data
    back = escpos_to_bitmap(data, 576)
    assert np.array_equal(back[: bm.shape[0]], bm)


def test_zpl_roundtrip():
    bm = render(Receipt([Text("שלום עולם", 28)], width=400, direction=uax9.RTL, lang="he"))
    lbl = zpl.label(bm)
    assert lbl.startswith(b"^XA") and lbl.rstrip().endswith(b"^XZ")
    assert np.array_equal(zpl_to_bitmap(lbl, bm.shape[1])[: bm.shape[0]], bm)


def test_rtl_text_starts_at_right_edge():
    bm = render(Receipt([Text("مرحبا", 28)], width=576))
    cols = np.where(bm.any(axis=0))[0]
    assert cols.min() > 576 / 2  # right-aligned by default in RTL


def test_digits_kept_by_default():
    assert layout.convert_digits("12.00", "keep") == "12.00"
    assert layout.convert_digits("12", "arabic") == "١٢"
    assert layout.convert_digits("12", "persian") == "۱۲"
    assert layout.convert_digits("١٢", "latin") == "12"


def test_zatca_tlv():
    b64 = zatca.tlv_base64("متجر", "300000000000003", datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc), "115.00", "15.00")
    d = zatca.decode(b64)
    assert d[1] == "متجر" and d[2] == "300000000000003" and d[4] == "115.00"
    with pytest.raises(zatca.ZatcaError):
        zatca.tlv_base64("x", "123", datetime.now(timezone.utc), "1", "0")


def test_cp864_lam_alef_and_order():
    forms = codepage.shape_forms("لا")
    assert forms == "\ufefb"
    out = codepage.document(["سلام"])
    assert out.startswith(b"\x1b@") and b"\x1bt" in out


def test_render_is_deterministic():
    assert np.array_equal(render(sample()), render(sample()))
