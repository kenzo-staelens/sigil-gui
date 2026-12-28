#!/usr/bin/env bash
# Run the unit tests on this machine without docker. Needs: pip install -e ".[test]"
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../.." && pwd)"

cd "$root"
exec python3 -B -m pytest tests
