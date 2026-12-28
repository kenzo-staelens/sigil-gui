# Contributing to sigil-ui

Thanks for your interest. This guide covers setup, tests and how to submit changes.

## Development Setup

1. **Clone the repository** and enter the folder.

2. **Use Python 3.11 or newer.** No virtual environment or install step is needed: missing dependencies
   (`sigil-cli`, `pyyaml`) are vendored into `./.deps` on the first run by `sigil_ui/bootstrap.py`. Do not edit or
   commit that folder.

3. **Start the server** to check your setup:

   ```bash
   python3 main.py
   ```

## Running Tests

Install the test extra and run the full suite from the repository root. `sigil-cli` is not on PyPI yet, so it
comes from GitHub first, as in CI:

```bash
pip install "sigil-cli @ git+https://github.com/kenzo-staelens/sigil"
pip install -e '.[test]'
pytest tests
```

The suite runs in parallel through pytest-xdist (`-n auto` in `pyproject.toml`). Use `pytest tests -n 0` to run it one
test at a time. Add or update tests for any new behaviour or bug fix.

## Local Development

Optional helpers live in [`.dev/`](.dev/README.md). `.dev/scripts/test-local.sh` runs the suite without Docker,
`.dev/scripts/test-matrix.sh` runs it on Python 3.11 to 3.13 in Docker, `.dev/scripts/docs.sh` serves
the Sphinx docs with live reload on `http://127.0.0.1:8000`, and `.dev/scripts/lint-md.sh` lints the markdown files.

## Submitting Changes

1. **Fork** the repository and create a **feature branch**.
2. **Write clear commit messages**, preferably imperative and concise.
3. **Make sure all tests pass** locally.
4. **Open a pull request** against the `main` branch, with a description of the change and the reason for it.

## AI-Assisted Development

This project is developed with AI assistance. Every contribution, whether it was written with or without AI tools,
needs human review and must be understood by the person who submits it.

## Reporting Issues

Use the repository's issue tracker. Please include:

- A clear description of the problem
- Steps to reproduce
- Expected and actual behaviour
- Python version and OS

Report security vulnerabilities privately, as described in [SECURITY.md](SECURITY.md).

## Licensing

By contributing, you agree that your contributions are licensed under the [AGPL-3.0](LICENSE) and that the maintainer
may also distribute them under the separate [commercial license](COMMERCIAL_LICENSE.md).

---

Thanks again for contributing!
