# PLAN (23 Dec 2026)

The owner decides, merges, pays and signs in. Claude Code builds and runs the gates. CP does the final check.

## Goal now

Office Mirror alone, free: 10 real users and one real translator's file that opens clean in Word. No sales target.

## Launch order

| Step | What | Opens when |
|---|---|---|
| 0 | Launch blockers | DONE: `ops/reports/LAUNCH-P0.md` |
| 1 | Office Mirror, free, 3 files a person | the owner's merge and steps (`ops/OWNER_STEPS.md`) |
| 2 | PII Shield (Arabic with French or English) | after step 1's goal, and the owner's decision below |
| 3 | PDF-RTL Access | after a check with NVDA |
| 4 | Receipt SDK | after a print on a real printer |
| - | RTL QA | when the owner names the repository |

Payment: none, for any engine, until a provider accepts in writing. The code for it is built and switched off
(`"selling": false` in `sites/config.json`).

## Owner's decisions (final)

- Zero spend: Render free, Cloudflare Pages, Resend, Apps Script, on a getyaquen.com subdomain. No card, no new domain.
- Mail: Resend only, from support@getyaquen.com. That address is never used for outreach. No cold or mass sending.
- Engines stay on the server.
- PDF for Spanish or Portuguese markets: KILLED as a product. The engine only detects and tags es and pt, silently. No
  Spanish page.
- Payout only to a bank outside Algeria.
- Prices below are proposals.

## Waiting for the owner's decision

1. PII test pages for the UK and France: before, after, or never. Proposal: not before step 1's goal; France only, UK
   dropped. Reasons: free tools with local restore already exist; a human check means the owner sees real personal data,
   which the owner's own rule forbids; the seller is outside the EU and the UK. The fine totals do not show small-firm
   demand: 98 % of the French total is two decisions.
2. Receipt SDK as a paid product: proposal: stop selling plans, keep the code. Two free libraries exist.
3. Device limits per licence (yearly 10, yearly_business 1000, others 3) and plan sizes.

What would reopen a killed item: Spanish PDF, three written requests from buyers who already refused the 2.99 USD tool.
UK PII, two written requests for Arabic and English documents from firms that accept software on their own machine.

## Architecture

- One repo, one Docker image, one Python process (FastAPI). Every uploaded file is opened in a separate limited process.
- `yq_platform/` shared code, `engines/` pure functions, `api/`, `sites/`, `gas/` (Apps Script store), `deploy/`, `sdk/`.
- No state on the service. Counters, limits, plans and revocations are in one Google Sheet, as keyed hashes only.
- `ENGINES` chooses which engines a copy serves. Now: `office`.

## Free trial

Office 3 files (10 MB each). PDF 3 files (10 MB, 30 pages). PII 50 requests a day. Receipt 30 a day with a TRIAL line.
One network: at most 12 trial files a day per file engine.

## Prices (proposals only)

| Engine | Proposal | Note of 23 Dec 2026 |
|---|---|---|
| Office Mirror | 9 USD for 10 files; 29 USD a month for 100 | PPT Productivity, slides only, is 59 to 179 USD a year |
| PII Shield | 39 USD a month | weak: free tools with restore exist |
| PDF-RTL Access | 49 USD for 500 pages; 199 USD a month for 5,000 | generic tools: 0.30 USD a page, 2.99 USD a document. Only the RTL repair can carry a price |
| Receipt SDK | 149 USD a year; 599 USD business | weak: two free libraries |

## Risks

1. Word rendering is NOT TESTED. If a translator's file is wrong in Word, step 1 fails: get the screenshots first.
2. Translation tools now claim right-to-left layout themselves (TranslateX, DeepL). The gap is files from any other route.
3. Render free sleeps after 15 minutes. The site says so.
4. Scanned PDFs are refused: no OCR.
