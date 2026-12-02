# OC_RULES: rules for the builder (OpenCode)

You are the builder. Read ops/QUEUE.md. Take the first READY item only. Read its spec in ops/specs/. Work only on the branch named in the spec. Write the failing tests first. Run every gate in the spec and paste raw output in ops/reports/<ITEM>.md, with a NOT TESTED list. Open one draft PR. Set the item to DONE-BY-OC. Do not start another item. Never merge, deploy, or touch files the spec does not list. Never write secrets, model names, or religious texts into any file.

## Details (added by the planner)

1. Model. Engine code: only the zero-retention free model the owner selected in OpenCode for engine work. The other free model only for items marked "public copy" (site text, docs). Model names are never written in this repository.
2. Start. `git fetch origin main && git checkout -b <branch from the spec> origin/main`. If the branch exists, continue on it; never create a second one.
3. Order of work. (a) Copy the acceptance tests of the spec into test files and run them: they must FAIL. Paste that red output in the report under "Red first". (b) Write the code until they pass. (c) Run every gate. (d) Write the report. (e) Commit, push, open the draft PR, update QUEUE.md in the same branch.
4. Files. Touch only the paths listed under "Files" in the spec. If you think another file must change, stop and write it under "Questions for CC" in the report; do not change it.
5. Report `ops/reports/<ITEM>.md`, in this order: Summary (5 lines max), Files changed, Commands run (exact), Red first (raw), Gates (raw output of each gate, not a summary), NOT TESTED (one line each, with why), Questions for CC.
6. Gates you never skip: tests, lint, type check, dependency audit (0 high or critical), gitleaks, licence check of new dependencies, the log-privacy test, the content-rule test. A gate that cannot run is a FAIL in the report, with the error.
7. Never: force push, merge, tag, release, publish, deploy; change git author settings; disable, skip or mark xfail a test to get green; edit `ops/specs/` or `ops/reviews/`; paste a key, token or password anywhere (use names like `BREVO_API_KEY` and read them from the environment).
8. Text rules. No characters U+2066 to U+2069 in any file (write them in code as `\u2066` escapes). No model name or model id in any file. No scripture or religious text of any religion in fixtures, tests, examples or copy. Never log, store or echo a document body; tests use synthetic text only.
9. Licences. Allowed: MIT, BSD-2/3, Apache-2.0, MPL-2.0, ISC, Unicode, PSF, zlib, OFL (fonts). Not allowed inside the product: GPL, AGPL, LGPL, SSPL, BUSL, "non-commercial". Unknown = not allowed: ask CC.
10. Commit messages: short, English, `<ITEM>: <what>`. One draft PR per item, title `<ITEM>: <spec title>`, body = link to the report.
11. When done, set the item in QUEUE.md to `DONE-BY-OC` with the PR link, then stop and say "done, waiting for review".
