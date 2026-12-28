Known limits
============

* Saving re-serialises YAML, so comments and anchors in definition files are lost. The data is preserved.
* Renaming a root command rewrites the ``depends`` and ``inherit`` entries of every other sigil, whoever owns them.
* Node positions are stored per browser (localStorage), not in the sigil files.
* JSON sigils (``manifest.json``) stay JSON. The Code tab always shows YAML.
* The collection manage dialog loads at most 200 collections, with no paging or filter.
* There is no password reset by email. An admin issues a reset link instead (see :doc:`../guide/accounts`).
* Web script source: scripts run unsandboxed and are fetched without credentials (see :doc:`../guide/web-source`).
* Accounts are sent over plain HTTP. Put https in front of the server when you expose it.
