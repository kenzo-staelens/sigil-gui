# Local development helpers

Optional helpers for working on sigil-ui: a Docker test matrix, a live-reloading docs preview and a markdown lint.
CI does not use them. Run every script from any directory; they locate the repository themselves.

## Prerequisites

- **Docker** with Compose v2 for the `docs`, `test` and `test-matrix` scripts.
- **Python 3.11 or newer** for `test-local.sh`.
- **Node.js with `npx`** for `lint-md.sh`. The linter is fetched on first use, pinned to `markdownlint-cli@0.43.0`.

## Scripts

All scripts live in `.dev/scripts/`.

- `test.sh [python] [sigil-ref]` builds `Dockerfile.test` for one cell and runs the unit tests in it. The
  defaults are Python `3.11` and the default branch of the sigil repository. Pass `default` or a git ref such as
  `v1.8.0` as the second argument. Images are tagged `sigil-ui-test:py<python>-<ref>` and kept as a build cache.
- `test-matrix.sh` runs `test.sh` for every cell and prints a summary table. It exits non-zero if any cell fails.
  Set `PYTHONS` (default `3.11 3.12 3.13`) and `SIGIL_REFS` (default `default`), both space separated.
- `docs.sh` builds and starts the `docs` service from `compose.docs.yml`. The Sphinx docs are served with live
  reload at `http://127.0.0.1:8000`. Set `DOCS_PORT` to bind another port. The `docs/` folder is mounted read-only.
- `lint-md.sh` runs `markdownlint-cli` with the repository's `.markdownlint.json` over every markdown file that
  git tracks or does not ignore.
- `test-local.sh` runs `python3 -B -m pytest tests` on the host, without Docker. Install the test extra first with
  `pip install -e '.[test]'`. Tests run in parallel through pytest-xdist; `pytest -n 0` runs them one by one.

## Compose files

- `compose.test.yml` defines one service per Python version: `py311`, `py312` and `py313`. The sigil ref comes
  from the `SIGIL_REF` environment variable (empty means the default branch). Run one cell with
  `docker compose -f .dev/compose.test.yml run --rm py312`, or select a ref with
  `SIGIL_REF=v1.8.0 docker compose -f .dev/compose.test.yml run --rm py313`.
- `compose.docs.yml` defines the `docs` service used by `docs.sh`.

## Docker build context

`Dockerfile.test` and `Dockerfile.docs` each have a `<Dockerfile>.dockerignore` next to them. BuildKit reads
these instead of a root `.dockerignore`, so the repository root stays untouched. They keep `data/`, `.deps/`,
`.git`, `__pycache__/` and `*.sqlite` out of the build context. The docs ignore file excludes everything except
`docs/requirements.txt`.

## Load test

`scripts/loadtest.sh` runs `loadtests/locustfile.py` against a throwaway sigil-ui server from `compose.load.yml`. The
server uses `Dockerfile.load` (with its own `.dockerignore`), the same Python and `SIGIL_REF` build args as the test
image, and a named volume for data that is removed afterwards.

- `loadtest.sh` starts the locust web UI at `http://127.0.0.1:8089`. Stop it with Ctrl-C.
- `loadtest.sh --headless USERS DURATION`, for example `--headless 10 15s`, runs without the UI. It exits non-zero if
  locust reports any failure.
- `LOAD_USERS` (default `4`) sets how many accounts `lt1` to `ltN` the test creates. Mentions need 2 or more.

Containers and the data volume of the `sigil-ui-load` project are removed on exit, including after errors. Other
containers are not touched.

## Notes

- `sigil-cli>=1.8.0` is not on PyPI yet, so the test image installs `sigil-cli` from
  `https://github.com/kenzo-staelens/sigil`. A ref must provide version 1.8.0 or newer, or the install fails.
- Test images are not removed automatically. List them with `docker image ls 'sigil-ui-test*'` and remove
  them with `docker image rm`.
