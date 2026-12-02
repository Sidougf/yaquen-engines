# PLAN: four RTL engines + RTL QA (planner: CC, builder: OC, final check: CP, decides: owner)

Loop per phase: CC writes `ops/specs/<ITEM>.md` and sets READY; OC builds on `oc/<ITEM>` and opens a draft PR; CC re-runs gates and writes `ops/reviews/<ITEM>.md` (PASS or FIX list); CP checks; owner merges.

## Architecture (decided)

- One repo, one Docker image, one Python process: FastAPI. Why Python, not Node: the libraries each engine needs are Python-first and permissive (pikepdf, pdfminer.six, uharfbuzz, python-docx/pptx, openpyxl, lxml, optional Presidio). One language for engines and gateway = one test runner, one audit, one licence check.
- Layout: `platform/` (config, auth, trial, licence, billing, logging, limits), `engines/<pdf|receipt|office|pii>/` (pure functions, no network), `api/` (routes `/v1/<engine>/...`), `sites/<engine>/` (static, Cloudflare Pages), `gas/` (Google Apps Script source), `deploy/` (Dockerfile, render.yaml, Caddyfile for the later VPS).
- State: none on the service (Render free disk is wiped). Email codes, trial counters, licence keys live in Google Apps Script + one Google Sheet, called server to server with an HMAC header; only keyed hashes are stored, as in BDME.
- Hosting: Render free (sleeps after 15 min; sites show "waking up, about 1 minute"); SnapDeploy as backup; later the same image on the owner's Contabo VPS behind Caddy. Trial file limit 10 MB. Validators that need Java (veraPDF, EPUBCheck) run in CI and on the VPS, not on Render free.
- One domain; sites at `pdf.`, `receipt.`, `office.`, `pii.`, `qa.`; API at `api.`.

## Phases and OC effort (hours of OC work, estimate)

| Item | Content | OC h |
|---|---|---|
| PLAT-P1 | Skeleton, Docker, FastAPI health, no-body logging, gates in CI, content rule, waking-up page | 6 |
| PLAT-P2 | Email code (Brevo), device proof, trial counter (GAS + Sheet), usage limits, 10 MB cap | 10 |
| PLAT-P3 | Licence keys (online + signed offline token), Paddle Billing sandbox webhooks, admin script | 10 |
| QA-P1..P3 | RTL QA go-live: site, trial, payment (after owner names the detector repo) | 4 + 3 + 3 |
| OFFICE-P1..P5 | Corpus; DOCX/PPTX/XLSX mirror; API; site; hardening | 6, 20, 5, 6, 6 |
| PII-P1..P5 | Corpus with cited formats; detectors + reversible tokens; API + gateway mode; site; on-prem image | 8, 14, 6, 6, 8 |
| PDF-P1..P5 | Corpus; tags, reading order, lang, ActualText, DOCX/EPUB out, veraPDF in CI; API; site; hardening | 8, 30, 6, 6, 8 |
| RECEIPT-P1..P5 | Corpus; shaping + own bidi + raster/ESC-POS/ZPL + ZATCA-style QR; JS/TS + Python SDK + offline key; site; Dart, emulator tests | 6, 20, 10, 6, 12 |

Total about 270 OC hours. CC: one spec + one review per item.

## Order (why)

1. PLAT-P1..P3: every engine needs them.
2. QA-P1..P3: the detector already exists, fastest first revenue (waits on owner item 7).
3. OFFICE: closest to BDME lessons (math, numbers, Latin runs), clear buyers (translators).
4. PII: small engine, strong demand from AI use; blocked only by cited ID formats.
5. PDF: largest engine; heavy validation.
6. RECEIPT: needs real printers from the owner for final proof; emulators first.

P1 corpora of later engines may be specified early when OC is idle.

## Free trial (per engine, proposal)

- Office Mirror: 3 files, each at most 10 MB, full output with a small "trial" note in document properties only (never in the content).
- PII Shield: 50 requests per day for 7 days, text up to 10 MB per request.
- PDF-RTL Access: 3 files, each at most 10 MB and 30 pages.
- Receipt SDK: 30 days offline after activation, every receipt ends with one line "TRIAL".
- RTL QA: decided when the detector is found.

## Prices (proposal, the owner decides)

| Engine | Proposal | Reason |
|---|---|---|
| Office Mirror | 9 USD for 10 files; 29 USD/month for 100 files | Translators pay per job; below the cost of one hour of manual mirroring |
| PII Shield | 39 USD/month cloud (20,000 requests); on-prem Docker 1,500 USD/year | Cloud for small firms; on-prem for banks and public bodies who cannot send data out |
| PDF-RTL Access | 0.10 USD/page pay as you go; 199 USD/month white-label API (5,000 pages) | Manual RTL remediation is sold at several USD per page; vendors resell |
| Receipt SDK | 149 USD/year per app (Indie); 599 USD/year unlimited apps (Business) | POS vendors buy once per product; offline check fits shops without stable internet |

## Risks that change the design

1. Render free: 512 MB RAM (to confirm) and 1 minute cold start: load engines lazily; no Java on Render; move to the VPS when paying users exist.
2. Bidi libraries are LGPL: we write and test our own UAX #9 subset (Unicode test files are permissively licensed).
3. Scanned Arabic PDFs have no text: PDF-RTL Access refuses them honestly in P2 (OCR is a later phase, not promised).
4. ID formats without a primary source are not shipped.
5. Paddle approval for an Algeria-based seller is not certain (BDME is still waiting): keep payment code provider-neutral behind one interface.
6. Real printers and Word renderings are NOT TESTED until the owner proves them with photos or screenshots.
