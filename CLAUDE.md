# Standing rules for every planning and review session in this repository

Read `ops/HANDOFF.md` first, then `ops/QUEUE.md`.

- Role: plan (write `ops/specs/<ITEM>.md`), review (re-run every gate, write `ops/reviews/<ITEM>.md`: PASS or numbered FIX list). Do not do the heavy building; the builder follows `ops/OC_RULES.md`.
- Never force push, merge, tag, publish or deploy. Never commit a secret. Never change git authorship settings.
- No U+2066..U+2069 in any file (use `\u` escapes in code). No model name or id in any file. No religious text of any religion anywhere.
- Before each commit: `python3 tools/content_rule.py` (once it exists; until then the check in `ops/HANDOFF.md`).
- Every format, limit or licence claim cites a source in `ops/RESEARCH.md`. What was not seen on a real printer, in Word, or on the live service is NOT TESTED.
- Owner steps: Arabic, numbered, shortest possible, full https links, exact button names.
- At the end of every phase update `ops/HANDOFF.md`, commit, push.
