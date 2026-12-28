Installation
============

Requirements
------------

* Python 3.11 or newer.
* pip. A checkout without an install also needs network access the first time it runs.

Install
-------

.. code-block:: bash

   pip install .
   sigil-ui --help

This installs the ``sigil-ui`` command. ``python -m sigil_ui`` runs the same entry point.

From a checkout
---------------

Without an install, run ``python3 main.py`` from the repository folder. Missing dependencies (``sigil-cli`` and
``pyyaml``) are vendored into ``./.deps`` on the first run, so nothing is written to your site-packages. The install
happens in a scratch folder that is renamed into place at the end, so an interrupted run leaves nothing behind.

Requirements for sigil clients
------------------------------

The Export *For web* stub and the ``/registry`` script source need sigil 1.8 or newer on the client side. See
:doc:`../guide/web-source`.
