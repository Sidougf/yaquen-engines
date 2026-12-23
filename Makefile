# Every gate in one command: make gates
PY ?= .venv/bin/python
# GHSA-rr9w-vmjp-9cg9 (Pillow, moderate): ImageMath divide/modulo only; this code never calls ImageMath; no fix released.
AUDIT_IGNORE = --ignore-vuln GHSA-rr9w-vmjp-9cg9

.PHONY: gates test lint types audit licences content secrets

gates: content lint types test audit licences secrets

test:
	$(PY) -m pytest

lint:
	$(PY) -m ruff check .

types:
	$(PY) -m mypy

audit:
	$(PY) -m pip_audit -r requirements.txt $(AUDIT_IGNORE)

licences:
	$(PY) tools/licence_check.py

content:
	$(PY) tools/content_rule.py

secrets:
	tools/secret_scan.sh
