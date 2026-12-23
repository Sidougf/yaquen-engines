# LAUNCH-P0: launch blockers (23 Dec 2026)

Base: commit 56e0935. Every behaviour test below was run on that commit first and failed. Tests are in
`tests/test_launch_blockers.py` (number = group) and `tests/test_langs.py`. A few group 2, 7 and 9 tests also fail on the
old code because they use a setting or field that did not exist.

| # | Blocker | Reproduced | Fix | Proof |
|---|---|---|---|---|
| 1 | No rate limits | 200 wrong codes then the right one accepted; 50 requests sent 50 mails; big bodies read on every route | 5 tries a code, 10 an inbox an hour; 3 mails an inbox an hour, 80 a day in all, 10 an address (IP) an hour; body cap on every route, webhook 256 KB. Counters live in the sheet, so a restart does not reset them | `test_1_*` |
| 2 | Closed mail provider | found in code, sites, docs | Resend only | `test_2_*` |
| 3 | Silent fallbacks | prod started without GAS_URL or mail key | prod refuses to start and names what is missing | `test_3_*`, CI step |
| 4 | Zip bomb, trial burned | a bomb killed the whole test process; a broken file cost a place | 50 MB unpacked cap, markup cap, separate process with 256 MB and 80 s; 422; a use counts only on success | `test_4_*` |
| 5 | Open /v1/pdf/check | unlimited, crashed by a bomb | 10 an hour per address, same limited process | `test_5_*` |
| 6 | PII | vault dropped, address swallowed next field, any 18 digits flagged | site restore form and key download, value stops at the next label, NIN only next to a label, limit stated in ar/fr/en | `test_6_*`, `tests/e2e/site_flow.py` |
| 7 | Billing | mail failure lost the licence; refund kept it; no meter; unlimited devices | event recorded after the mail; refund, chargeback and cancellation revoke; plans metered; device limits | `test_7_*`, `gas/test/harness.js` |
| 8 | Trial by new address and device | 24 files from one network | 12 trial files a day per network. A changing network still passes: friction, not a wall | `test_8_*` |
| 9 | Language | English file turned right to left; Persian, Urdu, Hebrew tagged ar-SA; es and pt PDFs tagged en | file without RTL text refused, nothing counted; ar, fa, ur, he, es, pt, fr, en detected and tagged | `tests/test_langs.py` |

## Found beyond the audit

- The buyer's browser could choose the plan and engine it was paying for: now read from the Paddle price only.
- X-Forwarded-For could be forged, which would have voided any per-address limit.
- A receipt of unlimited height could exhaust memory. A bad vault gave a 500.
- Slide titles centred by the master lost their centring (`test_pptx_keeps_inherited_centring`).

## Measured

Container at 512 MB, read-only disk: peak 272 MB; seven bomb and damaged files refused in 0.4 s or less; no restart. At
0.1 CPU: start 12 s, a small DOCX 2.4 to 3.5 s.

## NOT TESTED

- Word, PowerPoint and Excel 2016 rendering. LibreOffice is not Word.
- Real receipt and label printers. NVDA or any screen reader.
- Live Render, Cloudflare Pages, Resend delivery, Apps Script, Paddle (sandbox included).
- That Render passes the caller's address in `cf-connecting-ip`. If not, all callers share one limit.
- The per-network cap after a restart: it is in memory and starts again.
- Office language tags (es-ES, pt-BR, fr-FR) in Word's spelling checker.
