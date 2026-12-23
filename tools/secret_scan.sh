#!/usr/bin/env bash
# Secret scan gate: git history plus every tracked or new (not ignored) file.
set -euo pipefail
cd "$(dirname "$0")/.."
GL="${GITLEAKS:-gitleaks}"
"$GL" git --no-banner --redact -c .gitleaks.toml .
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
git ls-files -co --exclude-standard -z | xargs -0 -I{} cp --parents {} "$tmp"/
"$GL" dir --no-banner --redact -c .gitleaks.toml "$tmp"
