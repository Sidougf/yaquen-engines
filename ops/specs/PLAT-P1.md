# PLAT-P1: skeleton, Docker service, privacy-safe logging, gates in CI

Branch: `oc/PLAT-P1` from `origin/main`. Report: `ops/reports/PLAT-P1.md`. One draft PR into `main`.

## Goal

One Docker image that starts a FastAPI app on Render free, with: a health route, a size-capped upload route that never logs or stores the body, a "waking up" helper for the static sites, and every gate of ops/PLAN.md runnable with one command locally and in GitHub Actions. No accounts, trial, keys or payment yet (PLAT-P2, PLAT-P3). No engine code.

## Decisions you must follow

- Python 3.12. FastAPI + Uvicorn. Dependencies pinned with exact versions in `requirements.txt` (runtime) and `requirements-dev.txt` (gates). Runtime allowed now: fastapi, uvicorn, python-multipart. Nothing else at runtime.
- The shared package is `yq_platform/`, not `platform/`: a top-level `platform` package would shadow Python's standard `platform` module and break libraries.
- Config only from environment variables (`yq_platform/config.py`): `MAX_UPLOAD_BYTES` (default 10485760), `PORT` (default 8000), `ENV` (`dev` or `prod`), `ALLOWED_ORIGINS` (comma list, default empty). Unknown or bad value = startup error with the variable name only.
- Logging: one JSON line per request with exactly these keys: `ts, method, path, status, ms, bytes_in, req_id`. Never a header value, query string, body, filename, form field or client IP. Uvicorn's own access log is turned off.

## Files (only these)

```
.gitignore
.dockerignore
.gitleaks.toml
pyproject.toml                     # ruff + mypy + pytest config
requirements.txt
requirements-dev.txt
Makefile                           # target `gates` runs every gate in order, stops on first failure
yq_platform/__init__.py
yq_platform/config.py
yq_platform/logsafe.py             # request-log middleware
yq_platform/limits.py              # streaming size cap
api/__init__.py
api/main.py                        # app factory create_app(), routes below
deploy/Dockerfile                  # python:3.12-slim, non-root user, HEALTHCHECK on /health
deploy/render.yaml                 # one free web service, docker runtime, healthCheckPath /health
deploy/Caddyfile                   # for the later VPS: api.{$DOMAIN} -> app:8000, automatic TLS
deploy/docker-compose.vps.yml      # app + caddy, for the later VPS only (not run in this phase)
sites/_shared/wake.js              # waking-up helper (below)
sites/_shared/wake.html            # demo page using it, ar/fr/en strings
tools/content_rule.py              # content rule scanner (below)
tools/licence_check.py             # fails on any dependency outside the allow list
tools/content_markers.b64          # ALREADY WRITTEN by CC: do not edit
tests/test_health.py
tests/test_upload_limit.py
tests/test_log_privacy.py
tests/test_config.py
tests/test_content_rule.py
tests/test_wake_js.py              # runs sites/_shared/wake.js under node (node only, no npm packages)
.github/workflows/gates.yml
ops/reports/PLAT-P1.md
ops/QUEUE.md                       # only your row: state and PR link
```

## Routes

- `GET /health` -> 200 `{"ok": true, "service": "yaquen-engines", "version": "<from yq_platform.__version__>"}`, header `Cache-Control: no-store`.
- `POST /v1/ping-upload` (multipart, field `file`) -> 200 `{"bytes": <n>, "sha256": "<hex>"}`. Reads in chunks of 64 KiB; aborts with 413 `{"error": "too_large", "max_bytes": <n>}` as soon as the running total exceeds `MAX_UPLOAD_BYTES` (also checks `Content-Length` first when present). The body is never written to disk, logged, or kept after the response. This route exists to prove the cap and the log rule; later engines reuse `limits.py`.
- Every other path -> 404 `{"error": "not_found"}`. Errors never echo input.
- CORS: only `ALLOWED_ORIGINS`; none in `dev` unless set.

## wake.js (sites)

`wakeThenCall(apiBase, onState)` calls `GET {apiBase}/health` with a 4 s timeout; if it times out or fails, calls `onState("waking")` and retries every 5 s up to 120 s, then `onState("ready")` or `onState("down")`. `wake.html` shows: ar "الخدمة تستيقظ، دقيقة واحدة تقريبا", fr "Le service se réveille, environ une minute", en "The service is waking up, about one minute". No external scripts, no cookies, no storage.

## content_rule.py

Reads every file tracked by git (`git ls-files`), text only (skip binary by a NUL byte in the first 8 KiB), plus the text parts of `.docx`/`.pptx`/`.xlsx` (zip, `*.xml`). Fails on:
1. CR-1 any marker from `tools/content_markers.b64` (base64 of a UTF-8 JSON list of `[name, python_regex, sample]`; decode it at run time; never print the decoded list in full, print only the marker name, file and line number).
2. CR-2 each marker must match its own sample (proves the markers work).
3. CR-3 any character U+2066, U+2067, U+2068, U+2069 in any tracked file.
Skip only: `tools/content_markers.b64`. Exit 0 and print `PASS n / FAIL 0` when clean.

## Acceptance tests (write first, see them fail, then make them pass)

1. `test_health`: 200, body exactly as above, `Cache-Control: no-store`.
2. `test_upload_limit`: (a) 1 KiB -> 200 with correct length and sha256; (b) exactly `MAX_UPLOAD_BYTES` -> 200; (c) `MAX_UPLOAD_BYTES + 1` without Content-Length (chunked) -> 413; (d) with a lying small Content-Length and a big body -> 413; (e) tests set `MAX_UPLOAD_BYTES=2048` so they run fast.
3. `test_log_privacy`: upload a body containing the marker string `SECRET-BODY-7f3a` and the Arabic text "نص سري للاختبار", a filename `private-name.pdf`, a query `?email=a@b.c`, a header `Authorization: Bearer test-token-xyz`; capture all log output (root logger and uvicorn loggers, at DEBUG); assert none of those five strings appears; assert each log line is JSON with exactly the seven keys.
4. `test_config`: bad `MAX_UPLOAD_BYTES=abc` -> startup error whose message contains `MAX_UPLOAD_BYTES` and not `abc`.
5. `test_content_rule`: runs `tools/content_rule.py` on the repo -> exit 0; on a temp git repo with one file containing U+2067 (written by the test with an escape) -> exit 1; on a temp repo with a marker's sample -> exit 1.
6. `test_wake_js`: with a fake fetch that fails twice then succeeds, states are `waking`, then `ready`; with fetch always failing and the clock mocked, final state `down` after 120 s.
7. Docker: `docker build -f deploy/Dockerfile -t yq:p1 .` then `docker run -d -p 8000:8000 yq:p1`, `curl -fsS localhost:8000/health` returns the JSON; the container runs as a non-root user (`docker exec <id> id -u` is not 0). If Docker is not available where you run, say so in NOT TESTED and make sure the CI workflow does it.

## Gates (paste raw output of each in the report)

```
make gates
```
which runs, in this order:
1. `ruff check .` and `ruff format --check .`
2. `mypy --strict yq_platform api tools`
3. `pytest -q`
4. `pip-audit -r requirements.txt -r requirements-dev.txt` (0 high or critical; any finding listed in the report)
5. `gitleaks detect --source . --no-banner --redact` (config `.gitleaks.toml`, default rules)
6. `python tools/licence_check.py` (uses `pip-licenses --format=json`; allow list = ops/OC_RULES.md item 9; prints every package with its licence)
7. `python tools/content_rule.py`

`.github/workflows/gates.yml`: on pull_request and push to main; ubuntu-latest; Python 3.12; node 20 (for test_wake_js); installs gitleaks from its GitHub release with a pinned version and checksum; runs `make gates`; then the Docker build and health check of test 7. No secrets used by the workflow. Actions pinned to a full commit SHA.

## Do not

- Add any account, trial, licence, payment, email, database or engine code.
- Deploy anywhere or create a Render service (the owner does that from `deploy/render.yaml` later).
- Touch `ops/specs/`, `ops/reviews/`, `ops/PLAN.md`, `ops/RESEARCH.md`, `ops/OC_RULES.md`, `tools/content_markers.b64`.

## NOT TESTED list must include at least

- Render free real cold start time (owner deploys later).
- RAM use under Render's limit (measure `docker stats` idle and after 10 uploads, report the numbers).
