# PLAN: four RTL engines + RTL QA (builder: CC, final check: CP, decides: owner)

Owner order of 23 Dec 2026: "No more open code. You do it. The whole work." Claude Code now builds, runs every gate and reports; CP checks; the owner merges. The OpenCode loop (`ops/OC_RULES.md`) is kept only as a fallback.

## Architecture (decided)

- One repo, one Docker image, one Python process: FastAPI. Why Python, not Node: the libraries each engine needs are Python-first and permissive (pikepdf, pdfminer.six, uharfbuzz, python-docx/pptx, openpyxl, lxml, optional Presidio). One language for engines and gateway = one test runner, one audit, one licence check.
- Layout: `yq_platform/` (named so it does not hide Python's own `platform` module) (config, auth, trial, licence, billing, logging, limits), `engines/<pdf|receipt|office|pii>/` (pure functions, no network), `api/` (routes `/v1/<engine>/...`), `sites/<engine>/` (static, Cloudflare Pages), `gas/` (Google Apps Script source), `deploy/` (Dockerfile, render.yaml, Caddyfile for the later VPS).
- State: none on the service (Render free disk is wiped). Email codes, trial counters, licence keys live in Google Apps Script + one Google Sheet, called server to server with an HMAC header; only keyed hashes are stored, as in BDME.
- Hosting: Render free (sleeps after 15 min; sites show "waking up, about 1 minute"); SnapDeploy as backup; later the same image on the owner's Contabo VPS behind Caddy. Trial file limit 10 MB. Validators that need Java (veraPDF, EPUBCheck) run in CI and on the VPS, not on Render free.
- One domain; sites at `pdf.`, `receipt.`, `office.`, `pii.`, `qa.`; API at `api.`.

## Phases (status on 23 Dec 2026)

| Item | Content | Status |
|---|---|---|
| PLAT-P1..P3 | Skeleton, Docker, gates, email code, trial store (Apps Script), Ed25519 licences, Paddle webhook, 10 MB cap | BUILT, tests green; live Brevo, Apps Script and Paddle sandbox wait for the owner's accounts |
| OFFICE-P1..P5 | DOCX/PPTX/XLSX mirror, API, site, load test | BUILT; Word rendering NOT TESTED (owner screenshots needed) |
| PII-P1..P5 | Cited formats, detectors, reversible tokens, sealed vault, DOCX in place, gateway, site, on-prem = same Docker image | BUILT |
| PDF-P1..P5 | Re-tagging, logical text, structure tree, PDF/UA identifiers, DOCX/EPUB, veraPDF and EPUBCheck in CI, site | BUILT; veraPDF PDF/UA-1 PASS, EPUBCheck 0 errors; screen readers NOT TESTED |
| RECEIPT-P1..P5 | Own UAX #9, HarfBuzz, raster ESC/POS, ZPL, CP864, ZATCA TLV QR, JS + Python + Dart SDKs, offline licence, site | BUILT; real printers NOT TESTED |
| QA-P1..P3 | RTL QA go-live | WAITING: owner names the detector repo |

## Order (why)

1. PLAT-P1..P3: every engine needs them.
2. QA-P1..P3: the detector already exists, fastest first revenue (waits on owner item 7).
3. OFFICE: closest to BDME lessons (math, numbers, Latin runs), clear buyers (translators).
4. PII: small engine, strong demand from AI use; blocked only by cited ID formats.
5. PDF: largest engine; heavy validation.
6. RECEIPT: needs real printers from the owner for final proof; emulators first.

P1 corpora of later engines may be specified early when OC is idle.

## Free trial (per engine, proposal)

- Office Mirror: 3 files, each at most 10 MB, full output (nothing added to the document).
- PII Shield: 50 requests per day, text up to 10 MB per request.
- PDF-RTL Access: 3 files, each at most 10 MB and 30 pages.
- Receipt SDK: 30 receipts per day through the API, every trial receipt ends with one line "TRIAL".
- RTL QA: decided when the detector is found.

## Prices (proposal, the owner decides)

| Engine | Proposal | Reason |
|---|---|---|
| Office Mirror | 9 USD for 10 files; 29 USD/month for 100 files | Translators pay per job; below the cost of one hour of manual mirroring |
| PII Shield | 39 USD/month cloud (20,000 requests); on-prem Docker 1,500 USD/year | Cloud for small firms; on-prem for banks and public bodies who cannot send data out |
| PDF-RTL Access | 49 USD for 500 pages (about 0.10 USD/page); 199 USD/month white-label API (5,000 pages) | Manual RTL remediation is sold at several USD per page; vendors resell |
| Receipt SDK | 149 USD/year per app (Indie); 599 USD/year unlimited apps (Business) | POS vendors buy once per product; offline check fits shops without stable internet |

## Risks that change the design

1. Render free: 512 MB RAM (confirmed; we use about 65 MB) and 1 minute cold start: load engines lazily; no Java on Render; move to the VPS when paying users exist.
2. Bidi libraries are LGPL: we wrote our own full UAX #9; it passes all 91,707 Unicode 15.1 conformance lines.
3. Scanned Arabic PDFs have no text: PDF-RTL Access refuses them honestly in P2 (OCR is a later phase, not promised).
4. ID formats without a primary source are not shipped.
5. Paddle approval for an Algeria-based seller is not certain (BDME is still waiting): keep payment code provider-neutral behind one interface.
6. Real printers and Word renderings are NOT TESTED until the owner proves them with photos or screenshots.
