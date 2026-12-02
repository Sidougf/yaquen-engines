# HANDOFF (read first) - updated 2026-12-02

## Done
- Planning files: `ops/OC_RULES.md`, `ops/RESEARCH.md`, `ops/PLAN.md`, `ops/QUEUE.md`, spec `ops/specs/PLAT-P1.md`, `AGENTS.md` (points the builder to OC_RULES), `CLAUDE.md`, `tools/content_markers.b64` (11 content-rule markers, base64 JSON, each self-tested on its sample).
- Pushed on branch `claude/eager-cerf-rgway6`. The repo had no commits, so `main` does not exist yet.

## In progress
- PLAT-P1 is READY for the builder, after the owner creates `main` from this branch.

## Next 10 steps
1. Owner: create `main` from `claude/eager-cerf-rgway6` (https://github.com/Sidougf/yaquen-engines/branches, button "New branch").
2. Owner: in OpenCode on this repo, type "continue" -> builder does PLAT-P1.
3. CC: review PLAT-P1 (re-run `make gates`, Docker health check), write `ops/reviews/PLAT-P1.md`.
4. CC: write spec PLAT-P2 (email code via Brevo, device proof, trial counter in Apps Script + Sheet, 10 MB cap reuse).
5. Owner: Google account for Apps Script; Brevo API key saved as a Render secret later (never in a file).
6. CC: write spec PLAT-P3 (licence keys incl. signed offline token, Paddle sandbox webhooks).
7. Owner: name the repo or folder of the RTL QA detector (not found in khawarizm, sidougf.github.io, teacher-who-ships).
8. CC: QA-P1 spec once the detector is found.
9. CC: OFFICE-P1 spec (corpus + expected outputs).
10. CC: settle OPEN items in RESEARCH.md (Render RAM, IBAN lengths from SWIFT registry, Maghreb ID formats) before PII-P1.

## Decisions
- Shared package is `yq_platform/` (a top-level `platform` would shadow Python's standard module).
- Gateway in Python/FastAPI: engines' libraries are Python-first and permissive.
- No state on Render (ephemeral disk): trial, codes and keys in Apps Script + Sheet, hashed only.
- python-bidi and FriBidi are LGPL: not used; own UAX #9 subset tested with Unicode test files.
- veraPDF (MPL-2.0 option) and EPUBCheck run as separate processes, in CI and on the VPS only.

## How to run the gates (after PLAT-P1 is merged)
`make gates` (ruff, mypy --strict, pytest, pip-audit, gitleaks, licence check, content rule).
Until then, content check used by CC before commits: decode `tools/content_markers.b64` and grep all tracked files, plus a scan for U+2066..U+2069.

## Pitfalls
- Render free sleeps after 15 idle minutes (about 1 minute to wake); never keep it awake artificially.
- Never guess an ID or IBAN format: cite a primary source or leave it NOT TESTED.
