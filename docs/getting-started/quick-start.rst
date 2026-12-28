Quick start
===========

The checkout ships a ``sigil-ui.toml`` that turns accounts on: it creates the admin ``admin:change-me-please`` on the
first start and listens on port 8125. Flags win over the file, so the commands below override it. Change or remove the
file before you expose the server.

Single user, localhost
----------------------

Without accounts the server is a single trusted user on ``127.0.0.1``. Turn accounts off by removing
``sigil-ui.toml`` or the ``accounts`` and ``auth`` lines in it, then start:

.. code-block:: bash

   python3 main.py --port 8000

Open ``http://127.0.0.1:8000``. Create a sigil from the repository list.

With accounts
-------------

Passing ``--auth`` turns accounts on and creates that admin if the account database is empty:

.. code-block:: bash

   python3 main.py --auth admin:change-me-now --port 8000

Sign in as ``admin`` at ``http://127.0.0.1:8000``. Other accounts register themselves unless registration is off, or
the admin creates them under *Admin*. Continue with :doc:`../guide/accounts`.

Lost the admin password? See :ref:`reset-admin` in :doc:`../guide/accounts`.
