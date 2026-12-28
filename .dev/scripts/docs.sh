#!/usr/bin/env bash
# Serve the Sphinx docs with live reload on http://127.0.0.1:8000 (DOCS_PORT overrides the port).
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

exec docker compose -f "$here/../compose.docs.yml" up --build docs
