Project layout
==============

.. code-block:: text

   main.py                     entry point (stub, runs sigil_ui/cli.py)
   sigil_ui/cli.py             flags, --reset-admin, server start
   sigil_ui/__main__.py        python -m sigil_ui
   sigil_ui/bootstrap.py       dependency vendoring
   sigil_ui/config.py          flags, environment and config file precedence
   sigil_ui/model/             files <-> editable view, paths, yaml
   sigil_ui/store/             filesystem store, zip import/export
   sigil_ui/introspection/     schema from dataclasses + argparse
   sigil_ui/auth/              accounts, sessions, teams, sharing policy (sqlite)
   sigil_ui/analysis/          validation via sigil's own parser/resolver/builder, dependency graph
   sigil_ui/repository.py      use cases (save with revision check, cycle check, rename)
   sigil_ui/web/               http server, router, handlers
   sigil_ui/client/            WebSource for sigil clients
   sigil_ui/static/            the UI (ES modules, no build step)
   tests/                      pytest tests
   loadtests/                  locust scenarios for the JSON API
   docs/                       these pages (Sphinx, sphinx_rtd_theme)

Install the test extra, then run the tests from the repository root (in parallel by default, ``pytest -n 0`` for serial):

.. code-block:: bash

   pip install -e '.[test]'
   pytest tests
