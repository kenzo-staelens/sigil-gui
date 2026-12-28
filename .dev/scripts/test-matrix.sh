#!/usr/bin/env bash
# Run every python x sigil-ref cell through test.sh and print a summary table.
# Env: PYTHONS (default "3.11 3.12 3.13"), SIGIL_REFS (default "default", space separated).
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
pythons="${PYTHONS:-3.11 3.12 3.13}"
refs="${SIGIL_REFS:-default}"

failed=0
rows=()
for py in $pythons; do
    for ref in $refs; do
        if "$here/test.sh" "$py" "$ref"; then
            status=PASS
        else
            status=FAIL
            failed=$((failed + 1))
        fi
        rows+=("$(printf '%-8s %-20s %s' "$py" "$ref" "$status")")
    done
done

printf '\n%-8s %-20s %s\n' PYTHON REF RESULT
printf '%s\n' "${rows[@]}"

if (( failed > 0 )); then
    echo "$failed cell(s) failed" >&2
    exit 1
fi
