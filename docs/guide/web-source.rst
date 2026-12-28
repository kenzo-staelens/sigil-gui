Web source and web export
=========================

A sigil client that cannot see a local registry can read sigils over HTTP. The server offers a read-only datasource
under ``/registry``:

* ``/registry/index.json``
* ``/registry/<name>/files.json``
* ``/registry/<name>/<path>``
* ``/registry/<name>.zip``

``sigil_ui/client/web_source.py`` is the matching sigil ``DataSource``. It is self-contained, so copy it wherever you
need it. Its ``WebScriptSource`` loads a sigil's scripts from the same root, which needs sigil 1.8 or newer.

Access
------

* Public sigils are readable without credentials.
* Clients can send HTTP basic auth, or ``?token=<link token>`` for a link-shared sigil.
* Hidden sigils are left out of the index. Link-shared sigils are not listed.

Export for web
--------------

*Export* then *For web* downloads ``main.py`` and ``web_source.py``. The ``main.py`` is a stub that runs the sigil from
this server's ``/registry`` URL. It needs sigil 1.8. The sigil must be public.

.. warning::

   Running the exported stub executes the sigil's scripts as downloaded from the server. That is remote code execution
   by design. Only run sigils from servers you trust.

Limits
------

* Scripts run unsandboxed.
* Scripts are fetched without credentials. That means public sigils, or ``?token=`` in the root URL.
