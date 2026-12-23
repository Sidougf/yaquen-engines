# RESEARCH (checked 2026-12-02, updated 2026-12-23, one line per source)

Status words: CONFIRMED (primary source read), SECONDARY (only third-party), OPEN (must be settled in the named phase before any code depends on it).

## 1. Need and competitors (one honest line each)

- PDF-RTL Access: no tool found that names Arabic/Hebrew reading order and reversed copy as solved; generic automatic tools are cheap (section 8); by hand it is Acrobat by hand or freelancers. Risk: Arabic PDFs often have no real text (scans, broken ToUnicode), so part of the market needs OCR, which is out of P2 scope.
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

## 2. Licences (allowed: MIT, BSD, Apache-2.0, MPL-2.0, ISC, Unicode, PSF, zlib, OFL fonts; never GPL, AGPL, LGPL, SSPL, BUSL)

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
| veraPDF 1.28.2 (greenfield-apps, Maven Central) | PDF/UA validation | MPL-2.0 or GPL-3.0 dual (https://verapdf.org/home/) | OK under MPL-2.0, run as a separate CLI process, never linked. Java needs RAM: run in CI and on the VPS, not on Render free (512 MB). |
| EPUBCheck 5.4.0 | EPUB validation | BSD-3 per repo README (https://github.com/w3c/epubcheck) | OK; separate Java process in CI only (Maven Central org.w3c:epubcheck). |
| gitleaks | secret scan (dev tool) | MIT | OK (not shipped) |
| pip-audit, pip-licenses | gates (dev tools) | Apache-2.0, MIT | OK (not shipped) |

## 3. Reusable patterns from Sidougf/khawarizm (BDME), re-written, never copied

- Trial count: `hnome/release/site/netlify/functions/trial/handler.js`: verified email token + device id + soft IP cap per month; store only keyed hashes (HMAC) of email, device, IP; same document hash within 24 h counts once; signed give-back ticket (30 min), max 2 give-backs per email; nothing written to logs.
- Email code: `functions/verify-email`. Licence keys: `functions/licence`. Paddle: `functions/billing`, `functions/billing-webhook` (signature check before parsing). Key travels only in a URL fragment or a POST body, never in a query or a log.
- Content guard and identity gate: byte-identity of inputs that need no change; content-rule test run before each commit.

## 4. Hosting facts

- Render free web service: sleeps after 15 min without inbound traffic, wakes in about 1 min, 750 instance hours per month, ephemeral disk, may restart any time. https://render.com/docs/free (CONFIRMED). Consequence: no state on the service; trial and licence state live in Google Apps Script + a Google Sheet; the site shows "waking up".
- Free instance RAM: 512 MB, CONFIRMED on https://render.com/pricing (row "Free, 512 MB", 23 Dec 2026). Measured: the image idles at about 60 MB and stays under 70 MB in the load test. One worker, engines loaded lazily, no Java on Render.

## 5. Formats that need a primary source (no guessed formats)

- IBAN lengths: SWIFT IBAN Registry https://www.swift.com/standards/data-standards/iban (swift.com is blocked from the build machine), read through the registry data shipped in schwifty (MIT), file schwifty/iban_registry/generated.json: TN 24 (registry), DZ 26 and MA 28 marked "aspirational" (used nationally, not yet in the registry). The detector accepts any of the 127 lengths only when the ISO 13616 mod-97 check passes, so a wrong length cannot create a false IBAN. Checksum CONFIRMED.
- Algeria NIN: 18 characters, Executive Decree 10-210 of 16 Sep 2010 (https://www.id4africa.com/2019_event/presentations/InF3/4-Abderrazak-Henni-MOI-Algeria.pdf, Ministry of Interior slides). Position layout: OPEN for PII-P1 (find the Journal Officiel text at https://www.joradp.dz).
- Passports: ICAO Doc 9303 part 3 check digits (weights 7, 3, 1) https://www.icao.int/publications/pages/publication.aspx?docnum=9303; test uses the ICAO specimen line L898902C36UTO7408122F1204159ZE184226B<<<<<10. Shipped as format detector (TD3 line 2).
- UAE Emirates ID: 784-YYYY-NNNNNNN-C, Luhn check: https://learn.microsoft.com/en-in/purview/sit-defn-uae-identity-card-number. Shipped as format detector.
- Saudi national ID: 10 digits, first digit 1 for citizens, 2 for residents: SAMA rulebook https://rulebook.sama.gov.sa/en/node/2420. The check-digit method is not published by the NIC: detected only next to a label ("رقم الهوية", "ID"), no checksum claimed.
- Algeria NIN (18 digits): since the 23 Dec 2026 audit detected only next to a label; the position layout is not public.
- Morocco CIN and Tunisia CIN: no official public format found (searched 23 Dec 2026): detected only next to a label ("CIN", "رقم البطاقة الوطنية"), never as a bare pattern. Rule kept: no guessed formats.
- Phones: ITU-T E.164 country codes (213 DZ, 212 MA, 216 TN, 966 SA, 971 AE, ...) https://www.itu.int/rec/T-REC-E.164; local numbers detected only next to a label.
- ZATCA simplified invoice QR (TLV, base64): official guide https://zatca.gov.sa/en/E-Invoicing/Introduction/Guidelines/Documents/E-invoicing-Detailed-Technical-Guideline.pdf and Security Features standard https://zatca.gov.sa/ar/E-Invoicing/SystemsDevelopers/Documents/20230519_ZATCA_Electronic_Invoice_Security_Features_Implementation_Standards_vF.pdf. A forum copy claims "Arabic text should not be UTF-8 encoded": treat as WRONG until the official PDF says so (RECEIPT-P1 checks it). Our product is "ZATCA-style", never "ZATCA certified".

## 6. Owner's RTL QA detector

Searched: Sidougf/khawarizm (only plans: "Artemis later for RTL QA on mobile"), Sidougf/sidougf.github.io (site only), Sidougf/teacher-who-ships (empty). NOT FOUND. Owner item: name the repo or folder. Track QA (QA-P1 to QA-P3) waits for it.

## 7. Sources added while building (23 Dec 2026)

Link check on 23 Dec 2026: opened and confirmed: render.com/pricing, developer.paddle.com (both pages), developers.cloudflare.com/pages/configuration/headers. Not opened from the build machine because its network blocks the host (epson.biz, zebra.com, w3.org, resend.com, developers.google.com, osv.dev, itu.int, learn.microsoft.com, sama.gov.sa): the behaviour behind those links is proven by our tests and validators, the links themselves are LINK NOT RE-OPENED.


- Unicode 15.1 bidi conformance: BidiCharacterTest.txt and BidiBrackets.txt from https://github.com/unicode-org/unicodetools (unicode.org is blocked from the build machine; same files). Our UAX #9 passes all 91,707 lines. Python's unicodedata is also 15.1, so classes match.
- UAX #9 text: https://www.unicode.org/reports/tr9/ (rules P2-P3, X1-X10, W1-W7, N0-N2, I1-I2, L1-L2).
- Arabic presentation forms for CP864: from Unicode compatibility decompositions of U+FE70..U+FEFF (unicodedata). The ESC t table number for CP864 differs by printer model: NOT TESTED on hardware.
- ESC/POS raster GS v 0 and QR GS ( k: Epson ESC/POS reference https://download4.epson.biz/sec_pubs/pos/reference_en/escpos/ (GS v 0, GS ( k fn 165-181). ZPL ^GFA: Zebra ZPL programming guide https://docs.zebra.com/us/en/printers/software/zpl-pg/c-zpl-zpl-commands/r-zpl-gf.html.
- PDF/UA-1 (ISO 14289-1) checks as implemented by veraPDF 1.28.2; our output passes "PASS ua1" in tests (CI runs it on every push).
- EPUB Accessibility 1.1 metadata (schema:accessMode, accessibilityFeature, accessibilityHazard, accessibilitySummary): https://www.w3.org/TR/epub-a11y-11/. Our EPUB passes EPUBCheck 5.4.0 with 0 errors and 0 warnings.
- Paddle webhook signature (ts;h1 = HMAC-SHA256 of "ts:body"): https://developer.paddle.com/webhooks/signature-verification. Customer email lookup: GET /customers/{id} https://developer.paddle.com/api-reference/customers/get-customer.
- Resend email API: POST https://api.resend.com/emails, `Authorization: Bearer`, `Idempotency-Key` header, fields from, to, subject, text: read in Resend's own Python package 2.61.2 on PyPI (MIT, https://pypi.org/project/resend/); docs page https://resend.com/docs/api-reference/emails/send-email LINK NOT RE-OPENED (host blocked here). Free plan 3,000 a month and 100 a day: from the owner's audit of 23 Dec 2026.
- Paddle webhooks: 5 seconds to answer, then retries (live 60 attempts, sandbox 3 within about 1 minute) https://developer.paddle.com/webhooks/respond-to-webhooks; adjustment fields action, status, type, transaction_id https://developer.paddle.com/webhooks/adjustments/adjustment-updated; the price's own custom_data is in items[].price of https://developer.paddle.com/webhooks/transactions/transaction-completed (all opened 23 Dec 2026).
- Google Apps Script web apps: doPost, ContentService, LockService, script properties https://developers.google.com/apps-script/guides/web. Apps Script cannot read request headers, so the HMAC travels in the query (it carries no user data).
- Cloudflare Pages _headers file: https://developers.cloudflare.com/pages/configuration/headers/.
- Dependency advisory accepted: GHSA-rr9w-vmjp-9cg9 (Pillow 13.0.0, moderate, ImageMath integer divide/modulo only, no fixed release on 23 Dec 2026) https://osv.dev/vulnerability/GHSA-rr9w-vmjp-9cg9. We never call ImageMath. Re-check on every audit; remove the ignore when a fix ships.
- Noto fonts (OFL 1.1, bundling allowed): https://github.com/notofonts/arabic, https://github.com/notofonts/hebrew, https://github.com/notofonts/latin-greek-cyrillic.

## 8. Market check of 23 Dec 2026 (search results read; "listing" = a directory or the vendor's own words)

- Office Mirror, slides: PPT Productivity "Flip Slides" flips layout, text direction, table columns and chart axis; Windows add-in, 59, 119 or 179 USD per seat a year, 30-day trial. https://pptproductivity.com/pricing, https://pptproductivity.com/powerpoint-addin/refine-easier/powerpoint-flip-slides/powerpoint-flip-slides-translate-mirror
- Office Mirror, inside translation: TranslateX (vendor: Lisan) claims RTL/LTR mirroring for DOCX, PPTX, XLSX (listing) https://aws.amazon.com/marketplace/pp/prodview-ek5itgkplld7e. DeepL claims to keep right-to-left layout for Arabic and Hebrew documents, no detail on mirroring https://www.deepl.com/en/blog/vietnamese-thai-hebrew-launch, https://www.deepl.com/en/blog/deepl-welcomes-arabic
- Office Mirror, no tool found that mirrors a finished DOCX, PPTX and XLSX after any translator. Absence in search results is not proof.
- PDF: CASO Comply 0.30, 1.80 and from 12 USD a page https://casocomply.com/pricing. EasyAccessPDF 2.99 USD a document up to 200 pages https://easyaccesspdf.com/. FileRemediation: not found.
- Receipt: escpos_arabic 0.1.0 (MIT; shaping, bidi, CP864, raster, QR; no ZATCA; 60 downloads) https://pub.dev/packages/escpos_arabic. rtlprint 0.1.0 (MIT, 14 Dec 2026, ZATCA QR, "nobody has printed with it on a real printer yet") https://pypi.org/project/rtlprint/
- PII: PromptFence (reversible placeholders in the browser) https://chromewebstore.google.com/detail/finnndciaooekjpenlphcbdnhpdbfdcb; Shadow AI PII Firewall (restores locally) https://chromewebstore.google.com/detail/pcmenjkpnmlebjjbkcjeingkkjpehdec; Occlira, local, 159 one-time on GetApp https://www.getapp.com/all-software/a/occlira/; docs-anonymizer, free, offline https://pypi.org/project/docs-anonymizer/. Zentric: 2,000 free requests a month, 29 USD for 25,000 https://ping.mcp.so/server/zentric-protocol/ZentricProtocol. Not found: Maskwise, Velado, Agiloshield.
- Fines: CNIL 2025: 83 sanctions, 486,839,500 EUR, 98 % of it in two decisions (325 and 150 million) https://cnil.fr/fr/bilan-sanctions-2025. ICO 2025/26: 8 UK GDPR penalties, 32,402,373 GBP https://www.stephensonharwood.com/media/uhniz4tq/stephenson-harwood-the-ico-at-a-turning-point.pdf. AEPD 2025: 48,108,765 EUR https://www.aepd.es/prensa-y-comunicacion/notas-de-prensa/la-agencia-recibio-mas-de-30.000-reclamaciones-en-2025-un-64-mas; 325 fines per https://es-admin.bdo.global/getattachment/29fdc619-d1c8-40fd-af4f-57757c6ceb21/AEPD-2025.pdf?lang=es-ES
- Accessibility Act: small Czech fines (800 to 1,000 EUR) and a Caen court order against Carrefour are reported https://www.deque.com/blog/early-signs-of-eaa-enforcement-across-europe/, https://www.disabilityworld.org/articles/eaa-first-year-enforcement-report/ (SECONDARY; none about a PDF).
- EU adequacy list: Algeria not seen in the results; a transfer of personal data there needs other safeguards. https://commission.europa.eu/law/law-topic/data-protection/international-dimension-data-protection/adequacy-decisions_en (OPEN: read the full list before any PII sale in the EU or UK)
- Payment: Paddle works "with software businesses anywhere in the world with the exception of the unsupported countries listed"; Algeria is not on that list https://www.paddle.com/help/start/intro-to-paddle/which-countries-are-supported-by-paddle (the owner's own approval and the missing NIF stay OPEN). Freemius lists Algeria for makers https://freemius.com/help/documentation/selling-with-freemius/supported-countries (listing). Creem: not found.
- Language letters and words (`engines/langs.py`): plain function words and accented letters, no identity format.
