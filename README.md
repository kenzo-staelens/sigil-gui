# sigil-ui

Written with AI assistance: see [AI_NOTICE.md](AI_NOTICE.md).

Web UI to manage a repository of [sigil](https://github.com/kenzo-staelens/sigil) projects. Create, edit, share and
review command trees, scripts and dependencies in the browser. Each sigil stays a plain folder on disk.

## Install

```bash
pip install .
sigil-ui
```

Or run from a checkout without installing: `python3 main.py`. Needs Python 3.11 or newer. Missing dependencies are
vendored into `./.deps` on the first run.

## Quick start

```bash
python3 main.py --auth admin:change-me-now --port 8000
```

Open `http://127.0.0.1:8000` and sign in as `admin`. The checkout's `sigil-ui.toml` also turns accounts on, so change
or remove it before you expose the server.

## Configuration

Flags, `SIGIL_UI_<NAME>` environment variables and `sigil-ui.toml` settings. Run `sigil-ui --help` for the flags.

## Documentation

The full documentation is in [`docs/`](docs/) (Sphinx, sphinx_rtd_theme). It covers accounts, teams, collections,
issues, the web source, configuration and the project layout. Build it with
`python3 -m sphinx -b html docs docs/_build/html`.

## License

Licensed under the [GNU AGPL-3.0](LICENSE): if you run a modified version as a network service or distribute it, you
must publish your source under the same license. A separate [commercial license](COMMERCIAL_LICENSE.md) for private
use is available by agreement with the author.
