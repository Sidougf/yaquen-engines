# QUEUE

Since 23 Dec 2026 Claude Code builds and runs the gates itself (owner order). States: BUILT (code, tests and gates green on branch `claude/eager-cerf-rgway6`) · LIVE-WAIT (needs an owner account or a real-world check) · WAITING (needs an owner answer).

| # | Item | State | What is left |
|---|---|---|---|
| 1 | PLAT-P1..P3 (platform) | BUILT, LIVE-WAIT | Owner: Render, Brevo, Apps Script, Paddle sandbox (ops/OWNER_STEPS.md) |
| 2 | OFFICE-P1..P5 | BUILT, LIVE-WAIT | Owner: one Word 2016 screenshot of a mirrored DOCX and PPTX |
| 3 | PII-P1..P5 | BUILT | Owner: optional sample texts from real use (no real personal data) to tune labels |
| 4 | PDF-P1..P5 | BUILT, LIVE-WAIT | Screen reader check (NVDA) on one output: NOT TESTED |
| 5 | RECEIPT-P1..P5 | BUILT, LIVE-WAIT | Owner: print one receipt on a real 80 mm printer |
| 6 | QA-P1..P3 | WAITING | Owner: name the repository of the RTL QA detector |
| 7 | Sites | BUILT | Owner: domain, Cloudflare Pages projects; then put the API address in sites/config.json |
| 8 | Kotlin and C# SDKs | PLANNED | After the first paying receipt customer |
| 9 | OCR for scanned PDFs | PLANNED | Not promised on the sites |
