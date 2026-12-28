#!/usr/bin/env bash
# Lint tracked and unignored markdown files with the repository's .markdownlint.json.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../.." && pwd)"

cd "$root"
mapfile -t files < <(git ls-files --cached --others --exclude-standard -- '*.md')
exec npx --yes markdownlint-cli@0.43.0 --config .markdownlint.json "${files[@]}"
