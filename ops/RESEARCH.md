# RESEARCH (checked 2026-12-02, one line per source)

Status words: CONFIRMED (primary source read), SECONDARY (only third-party), OPEN (must be settled in the named phase before any code depends on it).

## 1. Need and competitors (one honest line each)

- PDF-RTL Access: no tool found that fixes Arabic/Hebrew reading order and reversed copy automatically; today it is Acrobat by hand or freelancers. Risk: Arabic PDFs often have no real text (scans, broken ToUnicode), so part of the market needs OCR, which is out of P2 scope.
  - https://www.wps.com/office-quick-solution/pdf-troubleshooting/how-to-ensure-arabic-and-farsi-pdf-accessibility-in-adobe-acrobat/ (Acrobat alone often not enough for RTL order; SECONDARY)
  - https://www.fiverr.com/adaexperts/create-ada-pdf-for-right-to-left-languages-like-arabic-farzi (manual RTL remediation is sold as a service: demand signal)
  - https://pdfremediator.apps.ucsd.edu/about (open first-pass remediator, says it does not guarantee PDF/UA)
  - https://pdfa.org/automating-pdf-accessibility-at-scale/ (PDFix/callas: generic at-scale remediation, no RTL focus)
- RTL Receipt SDK: existing ESC/POS libraries print raster but do no Arabic shaping or bidi; developers patch it per project. Risk: Dart has no maintained HarfBuzz binding, so Flutter needs FFI or a pre-shaping service.
  - https://docs.rs/crate/escpos/latest (raster + QR, no shaping)
  - https://github.com/mike42/escpos-php (no Arabic shaping)
  - https://www.pkgstats.com/pkg:receipt-image-printer (renders receipts as images, claims RTL: nearest competitor)
  - https://www.b4x.com/android/forum/posts/914687 (developers hit broken Arabic on ESC/POS: demand signal)
- RTL Office Mirror: CAT tools (Okapi and those built on it) leave RTL properties broken in PPTX; only a PowerPoint add-in flips slides. Risk: charts and SmartArt are hard; P2 must list what is not mirrored.
  - https://gitlab.com/okapiframework/okapi/-/issues/927 (PPTX RTL properties not handled)
  - https://gitlab.com/okapiframework/okapi/-/issues/1329 (Arabic PPTX direction wrong)
  - https://pptproductivity.com/powerpoint-addin/refine-easier/powerpoint-flip-slides/powerpoint-flip-slides-translate-mirror (closest competitor: PowerPoint only, manual)
  - https://learn.microsoft.com/en-us/globalization/input/mirroring (what must mirror)
- Maghreb PII Shield: Presidio and cloud DLP tools exist but have no Algeria/Morocco/Tunisia ID recognizers and weak Arabic. Risk: the value is only as good as the cited ID formats; several are OPEN below.
  - https://microsoft.github.io/presidio/supported_entities (no Maghreb entities)
  - https://raw.githubusercontent.com/microsoft/presidio/main/README.MD (MIT)

## 2. Licences (allowed list in ops/OC_RULES.md item 9)

| Library | Use | Licence | Verdict |
|---|---|---|---|
| PyMuPDF | PDF | AGPL-3.0 | FORBIDDEN |
| pikepdf (wraps qpdf, Apache-2.0) | PDF structure, tags | MPL-2.0 | OK |
| pdfminer.six | PDF text and positions | MIT | OK |
| HarfBuzz / uharfbuzz / harfbuzzjs | shaping | MIT / Apache-2.0 / MIT | OK |
| python-bidi | bidi | LGPL-3.0 (https://sources.debian.org/copyright/license/python-bidi/0.4.2-4) | NOT ALLOWED: write our own UAX #9 subset, tested with Unicode BidiCharacterTest.txt |
| GNU FriBidi | bidi | LGPL-2.1+ | NOT ALLOWED (same reason) |
| python-docx, python-pptx, openpyxl, lxml | Office | MIT, MIT, MIT, BSD-3 | OK |
| Presidio analyzer/anonymizer | PII base | MIT | OK (optional; regex + checksums may be enough) |
| FastAPI, Starlette, Pydantic, Uvicorn | API | MIT, BSD-3, MIT, BSD-3 | OK |
| qrcode (Python) | ZATCA QR | BSD | OK |
| veraPDF | PDF/UA validation | MPL-2.0 or GPL-3.0 dual (https://verapdf.org/home/) | OK under MPL-2.0, run as a separate CLI process, never linked. Java needs RAM: run in CI and on the VPS, not on Render free (512 MB). |
| EPUBCheck | EPUB validation | BSD-3 per repo README (https://github.com/w3c/epubcheck); W3C page says MIT | OK either way; separate CLI process. CC confirms LICENSE file in PDF-P1. |
| gitleaks | secret scan (dev tool) | MIT | OK (not shipped) |
| pip-audit, pip-licenses | gates (dev tools) | Apache-2.0, MIT | OK (not shipped) |

## 3. Reusable patterns from Sidougf/khawarizm (BDME), re-written, never copied

- Trial count: `hnome/release/site/netlify/functions/trial/handler.js`: verified email token + device id + soft IP cap per month; store only keyed hashes (HMAC) of email, device, IP; same document hash within 24 h counts once; signed give-back ticket (30 min), max 2 give-backs per email; nothing written to logs.
- Email code: `functions/verify-email` (Brevo). Licence keys: `functions/licence`. Paddle: `functions/billing`, `functions/billing-webhook` (signature check before parsing). Key travels only in a URL fragment or a POST body, never in a query or a log.
- Content guard and identity gate: byte-identity of inputs that need no change; content-rule test run before each commit.

## 4. Hosting facts

- Render free web service: sleeps after 15 min without inbound traffic, wakes in about 1 min, 750 instance hours per month, ephemeral disk, may restart any time. https://render.com/docs/free (CONFIRMED). Consequence: no state on the service; trial and licence state live in Google Apps Script + a Google Sheet; the site shows "waking up".
- Free instance RAM: 512 MB (OPEN: CC re-checks on https://render.com/docs/free in PLAT-P1 review). Consequence: one Python process, engines loaded lazily, no Java on Render.

## 5. Formats that need a primary source (no guessed formats)

- IBAN lengths: CONFIRM in the SWIFT IBAN Registry PDF https://www.swift.com/standards/data-standards/iban. Secondary sources disagree for Algeria (24 or 26) and Morocco (24 or 28); Tunisia 24. OPEN for PII-P1. Checksum = ISO 13616 mod 97 (CONFIRMED in the registry).
- Algeria NIN: 18 characters, Executive Decree 10-210 of 16 Sep 2010 (https://www.id4africa.com/2019_event/presentations/InF3/4-Abderrazak-Henni-MOI-Algeria.pdf, Ministry of Interior slides). Position layout: OPEN for PII-P1 (find the Journal Officiel text at https://www.joradp.dz).
- Morocco CIN, Tunisia CIN, Gulf IDs, passports (ICAO 9303 MRZ check digits: https://www.icao.int/publications/pages/publication.aspx?docnum=9303): OPEN for PII-P1. Rule: a format with no primary source is not shipped; it stays on the NOT TESTED list.
- ZATCA simplified invoice QR (TLV, base64): official guide https://zatca.gov.sa/en/E-Invoicing/Introduction/Guidelines/Documents/E-invoicing-Detailed-Technical-Guideline.pdf and Security Features standard https://zatca.gov.sa/ar/E-Invoicing/SystemsDevelopers/Documents/20230519_ZATCA_Electronic_Invoice_Security_Features_Implementation_Standards_vF.pdf. A forum copy claims "Arabic text should not be UTF-8 encoded": treat as WRONG until the official PDF says so (RECEIPT-P1 checks it). Our product is "ZATCA-style", never "ZATCA certified".

## 6. Owner's RTL QA detector

Searched: Sidougf/khawarizm (only plans: "Artemis later for RTL QA on mobile"), Sidougf/sidougf.github.io (site only), Sidougf/teacher-who-ships (empty). NOT FOUND. Owner item: name the repo or folder. Track QA (QA-P1 to QA-P3) waits for it.
