import io

import docx
import pytest

from engines.pii import detect, mask, open_vault, seal, unmask
from engines.pii.detectors import iban_ok, luhn_ok, mrz_td3_ok
from engines.pii.documents import mask_docx
from engines.pii.gateway import forward
from engines.pii.shield import VaultError


def kinds(text):
    return [(f.kind, f.value) for f in detect(text)]


def test_checksums():
    assert luhn_ok("4111111111111111") and not luhn_ok("4111111111111112")
    assert iban_ok("TN5910006035183598478831") and not iban_ok("TN5910006035183598478832")
    assert iban_ok("GB82WEST12345698765432")
    # ICAO 9303 specimen (Utopia)
    assert mrz_td3_ok("L898902C36UTO7408122F1204159ZE184226B<<<<<10")
    assert not mrz_td3_ok("L898902C37UTO7408122F1204159ZE184226B<<<<<10")


@pytest.mark.parametrize("text,kind", [
    ("contact: m.benali@example.dz", "EMAIL"),
    ("IBAN: GB82 WEST 1234 5698 7654 32", "IBAN"),
    ("Carte 4111 1111 1111 1111", "CARD"),
    ("Tél: +213 661 234 567", "PHONE"),
    ("الهاتف: 0661 23 45 67", "PHONE"),
    ("رقم التعريف الوطني: 109876543210987654", "NATIONAL_ID"),
    ("CIN: AB123456", "NATIONAL_ID"),
    ("Passeport n° 123456789", "PASSPORT"),
    ("Né le 12/03/1985", "BIRTH_DATE"),
    ("M. Karim Haddad", "PERSON"),
    ("السيد محمد بن علي", "PERSON"),
    ("adresse: 12 rue Didouche Mourad, Alger", "ADDRESS"),
])
def test_detects(text, kind):
    assert kind in [k for k, _ in kinds(text)], kinds(text)


@pytest.mark.parametrize("text", [
    "Le prix est 1200 DA, commande 2026-11-03.",
    "IBAN: TN59 1000 6035 1835 9847 8832",  # bad checksum
    "Carte 4111 1111 1111 1112",
    "الجملة العادية بلا بيانات شخصية والعدد 123456789.",
    "version 3.14.159, ISBN 978-3-16-148410-0",
])
def test_no_false_positive(text):
    assert kinds(text) == []


def test_mask_tokens_stable_and_reversible():
    t = "a@b.dz puis a@b.dz et c@d.ma"
    m = mask(t)
    assert m.text == "[EMAIL_1] puis [EMAIL_1] et [EMAIL_2]"
    assert unmask(m.text, m.mapping) == t


def test_no_change_is_identity():
    t = "نص بلا معطيات شخصية. Texte sans donnée personnelle."
    assert mask(t).text == t


def test_vault_sealed():
    v = seal(b"k" * 32, {"[EMAIL_1]": "a@b.dz"})
    assert "a@b" not in v
    assert open_vault(b"k" * 32, v) == {"[EMAIL_1]": "a@b.dz"}
    with pytest.raises(VaultError):
        open_vault(b"j" * 32, v)


def test_docx_masked_in_place_keeps_runs():
    d = docx.Document()
    p = d.add_paragraph("البريد: ")
    p.add_run("m.benali@").bold = True
    p.add_run("example.dz")
    p.add_run(" شكرا")
    buf = io.BytesIO()
    d.save(buf)
    out, m = mask_docx(buf.getvalue())
    d2 = docx.Document(io.BytesIO(out))
    assert d2.paragraphs[0].text == "البريد: [EMAIL_1] شكرا"
    assert d2.paragraphs[0].runs[1].bold
    assert m.mapping["[EMAIL_1]"] == "m.benali@example.dz"


def test_docx_without_pii_is_byte_identical():
    d = docx.Document()
    d.add_paragraph("لا شيء هنا")
    buf = io.BytesIO()
    d.save(buf)
    out, _ = mask_docx(buf.getvalue())
    assert out == buf.getvalue()


def test_gateway_provider_sees_only_tokens():
    seen = {}

    def fake(url, body, headers):
        seen["body"] = body.decode()
        return b'{"choices":[{"message":{"role":"assistant","content":"Bien recu [EMAIL_1]"}}]}'

    reply, counts = forward({"model": "m", "messages": [{"role": "user", "content": "mon mail a@b.dz"}]}, "https://x", None, fake)
    assert "a@b.dz" not in seen["body"] and "[EMAIL_1]" in seen["body"]
    assert reply["choices"][0]["message"]["content"] == "Bien recu a@b.dz"
    assert counts == {"EMAIL": 1}
