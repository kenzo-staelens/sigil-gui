#!/usr/bin/env bash
# Run the unit tests in one docker cell: test.sh [python] [sigil-ref]
# sigil-ref "default" (the default) means the default branch of the sigil repository.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
dev="$(cd "$here/.." && pwd)"
root="$(cd "$dev/.." && pwd)"

python="${1:-3.11}"
ref="${2:-default}"
[[ "$python" =~ ^3\.[0-9]+$ ]] || { echo "usage: test.sh [python e.g. 3.12] [sigil-ref]" >&2; exit 2; }
[[ "$ref" == default ]] && ref=""

tag="$(printf '%s' "${ref:-default}" | tr -c 'A-Za-z0-9_.-' '-')"
image="sigil-ui-test:py${python}-${tag}"

docker build \
    --build-arg "PYTHON_VERSION=$python" \
    --build-arg "SIGIL_REF=$ref" \
    -f "$dev/Dockerfile.test" \
    -t "$image" \
    "$root"
docker run --rm "$image"
