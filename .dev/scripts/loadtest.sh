#!/usr/bin/env bash
# Load test against a throwaway sigil-ui server: loadtest.sh            (web UI on http://127.0.0.1:8089)
#                                                loadtest.sh --headless USERS DURATION   (e.g. 10 15s)
# Exits non-zero when locust reports failures. Env: LOAD_USERS (accounts lt1..ltN, default 4), SIGIL_REF.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
compose=(docker compose -f "$here/../compose.load.yml")
usage() { echo "usage: loadtest.sh [--headless USERS DURATION]   e.g. --headless 10 15s" >&2; exit 2; }

locust=(-f /mnt/locust/locustfile.py --host http://server:8125)
ports=(--service-ports)
if [[ "${1:-}" == --headless ]]; then
    users="${2:-}"
    duration="${3:-}"
    [[ "$users" =~ ^[1-9][0-9]*$ && "$duration" =~ ^([0-9]+[hms])+$ && $# -eq 3 ]] || usage
    locust+=(--headless -u "$users" -r "$users" -t "$duration" --exit-code-on-error 1)
    ports=()  # headless does not need the web UI port
elif [[ $# -gt 0 ]]; then
    usage
fi

# Remove this run's containers and the data volume, whatever happened.
trap '"${compose[@]}" down -v --remove-orphans >/dev/null 2>&1 || true' EXIT

"${compose[@]}" build
"${compose[@]}" run --rm ${ports[@]+"${ports[@]}"} locust "${locust[@]}"
