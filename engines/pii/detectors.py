"""Personal data detectors for Arabic, French and mixed text (Maghreb and Gulf formats).

Two kinds of detector, so that no format is guessed:
- format detectors: the format and its check are published (sources in ops/RESEARCH.md section 5): e-mail, payment card
  (Luhn, ISO/IEC 7812), IBAN (ISO 13616 mod 97 + SWIFT registry lengths), passport MRZ (ICAO 9303 check digits),
  UAE Emirates ID (784 + 12 digits, Luhn), international phone numbers (E.164 country codes).
- label detectors: the value follows a label that names it ("CIN", "رقم بطاقة التعريف", "Nom", "العنوان", ...). They
  cover identifiers whose public format is not documented or carries no check (Moroccan and Tunisian CIN, Algerian NIN,
  Saudi ID, national phone numbers, names, addresses, birth dates) without inventing a pattern.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from .iban_registry import IBAN_LENGTHS


@dataclass(frozen=True)
class Finding:
    kind: str
    start: int
    end: int
    value: str
    method: str  # "format" or "label"


AR = "\u0600-\u06ff\u0750-\u077f"
_DIG = "0-9\u0660-\u0669\u06f0-\u06f9"


def _ascii_digits(s: str) -> str:
    return "".join(str(unicodedata.decimal(c)) if c.isdigit() else c for c in s)


def luhn_ok(digits: str) -> bool:
    total = 0
    for k, ch in enumerate(reversed(digits)):
        d = int(ch)
        if k % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def iban_ok(raw: str) -> bool:
    s = re.sub(r"\s", "", raw).upper()
    if len(s) < 15 or not s[:2].isalpha() or not s[2:4].isdigit():
        return False
    want = IBAN_LENGTHS.get(s[:2])
    if want is None or len(s) != want:
        return False
    moved = s[4:] + s[:4]
    num = "".join(str(int(c, 36)) for c in moved)
    return int(num) % 97 == 1


def mrz_digit(field: str) -> int:
    weights = (7, 3, 1)
    total = 0
    for k, ch in enumerate(field):
        v = 0 if ch == "<" else int(ch) if ch.isdigit() else ord(ch) - 55
        total += v * weights[k % 3]
    return total % 10


def mrz_td3_ok(line2: str) -> bool:
    if len(line2) != 44:
        return False
    try:
        return (
            mrz_digit(line2[0:9]) == int(line2[9])
            and mrz_digit(line2[13:19]) == int(line2[19])
            and mrz_digit(line2[21:27]) == int(line2[27])
        )
    except ValueError:
        return False


EMAIL = re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63})*\.[A-Za-z]{2,24}\b")
CARD = re.compile(rf"(?<![{_DIG}])(?:[{_DIG}][ -]?){{12,18}}[{_DIG}](?![{_DIG}])")
IBAN = re.compile(r"\b[A-Z]{2}[0-9]{2}(?:[ ]?[A-Z0-9]){11,30}\b")
EID = re.compile(rf"(?<![{_DIG}])784[- ]?[{_DIG}]{{4}}[- ]?[{_DIG}]{{7}}[- ]?[{_DIG}](?![{_DIG}])")
MRZ2 = re.compile(r"(?m)^[A-Z0-9<]{9}[0-9][A-Z<]{3}[0-9]{6}[0-9][MF<][0-9]{6}[0-9][A-Z0-9<]{14}[0-9<][0-9]$")
INTL_PHONE = re.compile(
    rf"(?<![\w+])(?:\+|00)(?:213|212|216|218|222|966|971|974|965|973|968|962|961|20|33|32|41|1|44|49|34|39)"
    rf"[ .\-]?(?:\(?[{_DIG}]\)?[ .\-]?){{7,12}}[{_DIG}](?![{_DIG}])",
)

_SEP = r"\s*(?:[:：=\-–]|(?i:n[°o])\.?|رقم)?\s*"
LABELS: dict[str, list[str]] = {
    "NATIONAL_ID": [
        r"CIN", r"CNIE", r"C\.I\.N", r"carte d['’]identit[ée](?: nationale)?", r"pi[eè]ce d['’]identit[ée]",
        r"national id(?: number)?", r"id number", r"رقم بطاقة التعريف(?: الوطنية)?", r"بطاقة التعريف(?: الوطنية)?",
        r"رقم البطاقة الوطنية", r"البطاقة الوطنية", r"رقم الهوية(?: الوطنية)?", r"الهوية الوطنية", r"رقم الإقامة",
        r"الإقامة", r"NIN", r"الرقم الوطني", r"رقم التعريف الوطني",
    ],
    "PASSPORT": [r"passeport", r"passport(?: no| number)?", r"جواز السفر", r"رقم جواز السفر"],
    "PHONE": [
        r"t[ée]l(?:[ée]phone)?\.?", r"mobile", r"portable", r"phone", r"gsm", r"whatsapp", r"الهاتف", r"هاتف",
        r"رقم الهاتف", r"الجوال", r"جوال", r"المحمول", r"النقال",
    ],
    "ACCOUNT": [r"RIB", r"CCP", r"compte(?: bancaire)?", r"account(?: number)?", r"الحساب", r"رقم الحساب", r"الحساب البريدي"],
    "BIRTH_DATE": [r"n[ée]e? le", r"date de naissance", r"date of birth", r"DOB", r"تاريخ الميلاد", r"تاريخ الازدياد", r"المولود في", r"المولودة في"],
}
_ID_VALUE = rf"[A-Z{_DIG}](?:[A-Z{_DIG}\- ]{{3,18}}[A-Z{_DIG}])"
_DATE = rf"[{_DIG}]{{1,4}}[/.\-][{_DIG}]{{1,2}}[/.\-][{_DIG}]{{1,4}}"
VALUE_RE = {
    "NATIONAL_ID": _ID_VALUE,
    "PASSPORT": _ID_VALUE,
    "PHONE": rf"\+?[{_DIG}](?:[{_DIG} .\-]{{6,16}})[{_DIG}]",
    "ACCOUNT": rf"[A-Z{_DIG}](?:[A-Z{_DIG} \-]{{6,32}})[A-Z{_DIG}]",
    "BIRTH_DATE": _DATE,
}

NAME_LABELS = [
    r"nom(?: et pr[ée]nom)?", r"pr[ée]nom", r"name", r"full name", r"الاسم(?: الكامل)?", r"اسم", r"اللقب",
    r"الاسم واللقب", r"المدعو", r"المدعوة",
]
HONORIFICS = [r"M\.", r"Mme", r"Mlle", r"Mr\.?", r"Mrs\.?", r"Ms\.?", r"Dr\.?", r"Me", r"السيد", r"السيدة", r"الآنسة", r"الأستاذ", r"الأستاذة", r"الدكتور", r"الدكتورة"]
_AR_LETTERS = "\u0621-\u063a\u0641-\u064a\u0671-\u06d3\u06fa-\u06fc\u064b-\u0652"
_STOP = r"(?:واللقب|اللقب|رقم|الهاتف|هاتف|العنوان|البريد|بطاقة|المولود|المولودة|تاريخ|الساكن|الساكنة|و?الحساب)(?![\u0621-\u064a])"
_AR_WORD = rf"(?!{_STOP})[{_AR_LETTERS}]{{2,}}"
_LAT_NAME = r"[A-ZÀ-Ý][a-zà-ÿ'’\-]+|[A-ZÀ-Ý]{2,}"
_NAME_WORDS = rf"(?:(?:{_AR_WORD})(?:\s+(?:{_AR_WORD})){{0,3}}|(?:{_LAT_NAME})(?:\s+(?:{_LAT_NAME})){{0,3}})"
ADDRESS_LABELS = [r"adresse", r"address", r"domicile", r"العنوان", r"الساكن ب", r"الساكنة ب", r"القاطن ب", r"المقيم ب"]
STREET = re.compile(
    rf"(?:(?<![\w])[{_DIG}]{{1,4}},?\s+(?:rue|avenue|av\.|bd|boulevard|cit[ée]|lot\.?|lotissement|r[ée]sidence|impasse|route)\s+[^\n,;]{{2,60}})"
    rf"|(?:(?:حي|شارع|نهج|زنقة|درب|تجزئة|إقامة|عمارة)\s+[^\n،,;]{{2,50}})",
    re.IGNORECASE,
)


def _label_re(labels: list[str], value: str) -> re.Pattern[str]:
    return re.compile(rf"(?:(?<![\w])(?i:{'|'.join(sorted(labels, key=len, reverse=True))})){_SEP}(?P<v>{value})")


LABEL_RES = {k: _label_re(v, VALUE_RE[k]) for k, v in LABELS.items()}
NAME_LABEL_RE = re.compile(rf"(?:(?<![\w])(?i:{'|'.join(sorted(NAME_LABELS, key=len, reverse=True))})){_SEP}(?P<v>{_NAME_WORDS})")
HONORIFIC_RE = re.compile(rf"(?:(?<![\w])(?:{'|'.join(sorted(HONORIFICS, key=len, reverse=True))}))\s+(?P<v>{_NAME_WORDS})")
ADDRESS_LABEL_RE = re.compile(rf"(?:(?<![\w])(?i:{'|'.join(sorted(ADDRESS_LABELS, key=len, reverse=True))})){_SEP}(?P<v>[^\n;.]{{4,120}})")


# Where a value must stop: the label of the next field on the same line.
_NEXT_LABELS = [*(x for v in LABELS.values() for x in v), *NAME_LABELS, *ADDRESS_LABELS, r"e-?mail", r"courriel",
                r"البريد(?: الإلكتروني)?", r"IBAN", r"date"]
_GAP = r"[\s,،|/–—-]"
NEXT_LABEL = re.compile(  # a known label, followed by a separator or by a number
    rf"{_GAP}+(?i:{'|'.join(sorted(_NEXT_LABELS, key=len, reverse=True))})(?![\w])\s*(?:[:：=]|(?:n[°o]\.?|رقم)?\s*[+{_DIG}])")
NEXT_FIELD = re.compile(rf"{_GAP}+[^\W\d_][\w'’.]*\s*[:：]")  # any other field: one word and a colon


def _own_end(text: str, start: int, end: int) -> int:
    """Where the value that starts at ``start`` really ends: before the label of the next field on the same line."""
    for rx in (NEXT_LABEL, NEXT_FIELD):
        m = rx.search(text, start, min(len(text), end + 8))  # the label may straddle the end of the greedy match
        if m and m.start() < end:
            end = m.start()
    return start + len(text[start:end].rstrip(" \t.،,|/–—-"))


def detect(text: str, kinds: set[str] | None = None) -> list[Finding]:
    found: list[Finding] = []

    def add(kind: str, s: int, e: int, method: str) -> None:
        if kinds is None or kind in kinds:
            found.append(Finding(kind, s, e, text[s:e], method))

    for m in EMAIL.finditer(text):
        add("EMAIL", m.start(), m.end(), "format")
    for m in IBAN.finditer(text):
        if iban_ok(m.group(0)):
            add("IBAN", m.start(), m.end(), "format")
    for m in MRZ2.finditer(text):
        if mrz_td3_ok(m.group(0)):
            add("PASSPORT_MRZ", m.start(), m.end(), "format")
    for m in EID.finditer(text):
        d = re.sub(r"\D", "", _ascii_digits(m.group(0)))
        if luhn_ok(d):
            add("NATIONAL_ID", m.start(), m.end(), "format")
    for m in CARD.finditer(text):
        d = re.sub(r"\D", "", _ascii_digits(m.group(0)))
        if 13 <= len(d) <= 19 and luhn_ok(d) and len(set(d)) > 1:
            add("CARD", m.start(), m.end(), "format")
    for m in INTL_PHONE.finditer(text):
        add("PHONE", m.start(), m.end(), "format")
    for kind, rx in LABEL_RES.items():
        for m in rx.finditer(text):
            end = _own_end(text, m.start("v"), m.end("v"))
            if end - m.start("v") >= 4:
                add(kind, m.start("v"), end, "label")
    for m in NAME_LABEL_RE.finditer(text):
        add("PERSON", m.start("v"), m.end("v"), "label")
    for m in HONORIFIC_RE.finditer(text):
        add("PERSON", m.start("v"), m.end("v"), "label")
    for m in ADDRESS_LABEL_RE.finditer(text):
        end = _own_end(text, m.start("v"), m.end("v"))
        if end - m.start("v") >= 4:
            add("ADDRESS", m.start("v"), end, "label")
    for m in STREET.finditer(text):
        add("ADDRESS", m.start(), _own_end(text, m.start(), m.end()), "format")
    return _resolve_overlaps(found)


_PRIORITY = {"EMAIL": 0, "IBAN": 1, "PASSPORT_MRZ": 2, "CARD": 3, "NATIONAL_ID": 4, "PASSPORT": 5, "PHONE": 6,
             "ACCOUNT": 7, "BIRTH_DATE": 8, "PERSON": 9, "ADDRESS": 10}


_TRIMMABLE = {"PERSON", "ADDRESS"}


def _resolve_overlaps(found: list[Finding]) -> list[Finding]:
    found.sort(key=lambda f: (f.start, _PRIORITY[f.kind], -(f.end - f.start)))
    out: list[Finding] = []
    for f in found:
        if out and f.start < out[-1].end:
            prev = out[-1]
            better = _PRIORITY[f.kind] < _PRIORITY[prev.kind] or (
                _PRIORITY[f.kind] == _PRIORITY[prev.kind] and f.end - f.start > prev.end - prev.start
            )
            if not better:
                continue
            if prev.kind in _TRIMMABLE and f.start > prev.start:
                cut = prev.value[: f.start - prev.start].rstrip(" ,،:;-")
                if len(cut) >= 4:
                    out[-1] = Finding(prev.kind, prev.start, prev.start + len(cut), cut, prev.method)
                    out.append(f)
                    continue
            out[-1] = f
            continue
        out.append(f)
    return out
