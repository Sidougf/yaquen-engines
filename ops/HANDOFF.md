# HANDOFF (23 Dec 2026)

Read this first, then `ops/QUEUE.md`. Branch: `claude/eager-cerf-rgway6` (no `main` yet).

## Done
- All launch blockers of the owner's audit reproduced, fixed and tested: `ops/reports/LAUNCH-P0.md`. Tests:
  `tests/test_launch_blockers.py`, `tests/test_langs.py`. Not merged, not deployed.
- Office-only free launch prepared: `ENGINES=office` in `render.yaml`, `"selling": false` in `sites/config.json`.
- Four engines, SDKs (JS, Python, Dart), Apps Script store, sites in ar/fr/en. CI: `.github/workflows/gates.yml`.
- Seen here on 23 Dec 2026: veraPDF PDF/UA-1 PASS and EPUBCheck clean; container under 512 MB: peak 272 MB, all bomb
  files refused, no restart.

## In progress
- Nothing half-written. Waiting for the owner: merge, `ops/OWNER_STEPS.md`, and the decisions in `ops/PLAN.md`.

## Next 10 steps
1. Owner steps 1 to 4 (`ops/OWNER_STEPS.md`): Office Mirror alone, free, on office.getyaquen.com.
2. Live check: `/health`, a code mail through Resend, one file, the row in the sheet.
3. Live check that `cf-connecting-ip` really carries the caller's address on Render (NOT TESTED): two networks must have
   separate limits. If the header is missing, all callers share one limit (safe, but too strict).
4. Word 2016 screenshots of a mirrored DOCX and PPTX (NOT TESTED).
5. Ten real users; one real translator's file comes back right in Word.
6. PII Shield, if the owner says so: `ENGINES=office,pii` and its site in `ALLOWED_ORIGINS`.
7. NVDA on a remediated PDF (NOT TESTED), then PDF.
8. A print on a real 80 mm printer (NOT TESTED), then Receipt.
9. Payment only after a provider accepts in writing: sandbox prices with custom data on the PRICE, then test
   purchase, refund and cancellation. Sandbox gives up after 3 attempts in about a minute: wake the server first.
10. RTL QA once the owner names the repository.

## Decisions
- `scope=auto` refuses a file without right-to-left text (`no_rtl_text`, nothing counted): it is not the translated file.
- Language of right-to-left runs is detected (ar, fa, ur, he); es, pt, fr, en are tagged silently.
- Email: Resend only (owner, 23 Dec 2026). Sender support@getyaquen.com.
- Files are opened only in a child process (`yq_platform/sandbox.py`: 256 MB, 80 s, one at a time). Never parse an upload
  in the API process.
- What was bought comes from the custom data of the Paddle PRICE, never from the browser.
- A use counts only on success. Limits that must survive a restart are in the store; per-IP limits are in memory.
- `ENV=prod` refuses to start with a missing setting. `ENV=onprem` is the customer's own copy (no trial, mail, billing).
- Device limits (yearly 10, yearly_business 1000, others 3) are a proposal: the owner decides.
- Python + FastAPI, one image, stateless; state in Apps Script + Sheet (keyed hashes only).
- No LGPL/GPL/AGPL: own bidi; pikepdf (MPL-2.0) not PyMuPDF; validators only as separate Java processes in CI.
- Licence = Ed25519 token `YQ1.<payload>.<sig>`; key derived from Render-generated `LICENCE_SEED`; public key at
  `GET /v1/licence/public-key`. Changing the seed invalidates all licences.
- Office trial adds nothing to documents; receipt trial adds one `TRIAL` line; PDF trial up to 30 pages.

## How to run the gates
```
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
make gates                         # needs gitleaks on PATH (go install github.com/zricethezav/gitleaks/v8@v8.30.1)
node gas/test/harness.js
(cd sdk/js && node --test test/*.test.js)
CHROMIUM_PATH=... python tests/e2e/site_flow.py   # browser walk of the sites
```

## Pitfalls
- Mirroring a PPTX (or a DOCX with floating drawings) twice moves the shapes back: send the original, not the result.
- LibreOffice does not draw a slide table right to left even when the file says so: only PowerPoint can prove it.
- FastAPI request models are defined inside `create_app`: do not add `from __future__ import annotations` to api/main.py.
- `platform` is a Python module name: the package is `yq_platform`.
- Docker builds behind an inspecting proxy: pass the CA as build secret `ca` (Dockerfile handles it; absent elsewhere).
- Apps Script cannot read headers: the HMAC is the `sig` query parameter.
- No U+2066..U+2069 anywhere; run `python3 tools/content_rule.py` before each commit.
