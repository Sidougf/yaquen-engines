# API

Base address: the Render service (for example `https://yaquen-engines.onrender.com`), later `https://api.<domain>`.
Every engine call needs one of:

- `X-Licence-Key: YQ1....` (a paid licence; the key covers one engine or all), or
- `X-Session: ...` (free trial, from the email code flow below).

Errors are JSON `{"error": "<code>"}` with an HTTP status. Files are processed in memory and never stored or logged.
Upload limit: 10 MB (`413 too_large`). Responses that return a file carry a header `X-Yq-Report` (base64url JSON:
access mode, trial use left, engine statistics).
A use is counted only when the engine delivers: a `4xx` or `5xx` answer costs nothing.

## Free trial

| Call | Body | Answer |
|---|---|---|
| `POST /v1/auth/start` | `{"email": "...", "lang": "ar"}` | `{"challenge": "..."}` and a 6-digit code by email |
| `POST /v1/auth/verify` | `{"challenge", "code", "device"}` (device: 16-64 letters, digits, `-` or `_`) | `{"session": "..."}` (30 days) |
| `POST /v1/trial/give-back` | `{"ticket": "..."}` (from the report of a failed result) | `{"ok": true}`, at most 2 times |

Codes: 3 mails per inbox an hour, 5 tries per code, 10 tries per inbox an hour; over it `429 too_many_requests` with
`Retry-After`.

Limits: Office 3 files, PDF 3 files of at most 30 pages, PII 50 requests a day, Receipt 30 a day (each ends with
`TRIAL`). The same file within 24 hours counts once. Over the limit: `402 trial_over`.

## Engines

| Call | Input | Output |
|---|---|---|
| `POST /v1/office/mirror` | form: `file` (.docx/.pptx/.xlsx), `scope` = `auto` or `all`, `lang` = `ar-SA`, `ar-DZ`, `ar-MA`, `ar-TN`, `ar-EG`, `fa-IR`, `ur-PK`, `he-IL` | the mirrored file |
| `POST /v1/pdf/remediate` | form: `file` (.pdf), `output` = `pdf`/`docx`/`epub`, `title`, `alt` = JSON `{"<page>:<n>": "text"}` | accessible PDF, DOCX or EPUB; report has checks |
| `POST /v1/pdf/check` | form: `file` | `{"passed": [...], "failed": [...], "verapdf": "pass/fail/not_run"}` (no licence needed; 10 an hour per address) |
| `POST /v1/pii/mask` | `{"text": "...", "kinds": ["EMAIL", ...]}` | `{"text", "counts", "vault"}` |
| `POST /v1/pii/unmask` | `{"text", "vault"}` | `{"text"}` |
| `POST /v1/pii/mask-file` | form: `file` (.docx masked in place; .pdf/.pptx/.xlsx/.txt as text) | `{"file": base64, "name", "media", "counts", "vault"}` |
| `POST /v1/pii/gateway` | a chat request `{"messages": [...]}` (licence only; `PII_UPSTREAM_URL` set by the operator) | the provider's answer with tokens put back |
| `POST /v1/receipt/render` | `{"items": [...], "width": 576, "direction": "rtl", "digits": "keep", "output": "escpos"/"zpl"/"png"/"cp864", "zatca": {...}}` | printer bytes or PNG |
| `POST /v1/licence/activate` | `{"key", "device"}` | a device-bound licence for offline use; `403 too_many_devices` over the plan's limit (yearly 10, yearly_business 1000, others 3) |
| `POST /v1/billing/paddle-webhook` | Paddle event, header `Paddle-Signature` | `{"ok": true}`; `503` when the licence mail failed, so that Paddle sends the event again |

Receipt items: `{"type": "text", "text", "size", "align": "start/center/end", "bold"}`, `{"type": "pair", "label",
"value"}`, `{"type": "rule"}`, `{"type": "feed", "dots"}`, `{"type": "qr", "data"}`.

PII kinds: `EMAIL`, `IBAN`, `CARD`, `PASSPORT_MRZ`, `NATIONAL_ID`, `PASSPORT`, `PHONE`, `ACCOUNT`, `BIRTH_DATE`,
`PERSON`, `ADDRESS`. Sources for every format: `ops/RESEARCH.md` section 5.

## SDKs

- JavaScript/TypeScript: `sdk/js` (no dependency; offline licence check with WebCrypto Ed25519).
- Python: `sdk/python/yaquen_client.py` (standard library; offline check needs `cryptography`).
- Dart/Flutter: `sdk/dart` (`http`, `cryptography`).

Common errors: `422 no_rtl_text` (Office: the file holds no Arabic, Persian, Urdu or Hebrew text), `413 too_large`, `415` wrong file type, `422 unreadable_file` / `package_too_large` (over 50 MB unpacked) /
`too_complex` (over the memory or time limit), `402 trial_over` / `plan_used_up`, `403 licence_revoked`, `503 busy`.

## Plans

Office: pack 10 files, monthly 100. PDF: pack 500 pages, monthly 5,000. PII: monthly 20,000 requests. Receipt and
on-premise PII are not counted. A monthly renewal sends a new licence.

## Paddle setup

Every Paddle PRICE must carry custom data `{"engine": "office|pdf|pii|receipt", "plan": "pack|monthly|yearly|yearly_business"}`.
It is the only source of what was bought; custom data sent by the browser is ignored, and prices without it (other
products of the account) are ignored. Events to send: `transaction.completed`, `adjustment.created`, `adjustment.updated`,
`subscription.canceled`. An approved full refund or a chargeback revokes the licence; a partial refund does not.
A chargeback that Paddle later wins is restored by hand: delete its row in the sheet `revoked`.

## On-premise copy (PII Shield)

Same image with `ENV=onprem`, `TOKEN_SECRET` (32 characters or more) and `LICENCE_PUBLIC_KEY`. No mail, no trial, no
billing, and nothing is sent out.
