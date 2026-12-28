Configuration
=============

Settings come from four places. The first one that sets a key wins:

1. command-line flag
2. ``SIGIL_UI_<NAME>`` environment variable
3. config file (TOML)
4. built-in default

Flags
-----

.. list-table::
   :header-rows: 1
   :widths: 25 20 20 35

   * - Flag
     - Config key
     - Default
     - Meaning
   * - ``--host ADDR``
     - ``host``
     - ``127.0.0.1``
     - Bind address. Use it beyond localhost only with accounts on.
   * - ``--port N``
     - ``port``
     - ``8000``
     - Listening port.
   * - ``--data DIR``
     - ``data``
     - ``./data``
     - Repository folder, one sub-folder per sigil. In a checkout the path is relative to ``main.py``. Installed, it is
       relative to the working directory.
   * - ``--accounts``
     - ``accounts``
     - off
     - Require sign-in. Sigils get owners, sharing and teams.
   * - ``--auth USER:PASSWORD``
     - ``auth``
     - none
     - Implies ``--accounts``. Creates this admin only while there are no accounts yet.
   * - ``--registration`` / ``--no-registration``
     - ``registration``
     - on
     - Whether visitors can create their own account. Admins always can.
   * - ``--config FILE``
     - (``SIGIL_UI_CONFIG``)
     - ``sigil-ui.toml`` beside ``main.py``
     - TOML file to read. A missing file given explicitly is an error. A missing default file is ignored.
   * - ``--reset-admin USERNAME``
     - none
     - none
     - Set a new password for that admin, print it once, end its sessions and tokens, and exit. No server starts. See
       :doc:`../guide/accounts`.

Environment variables
---------------------

``SIGIL_UI_HOST``, ``SIGIL_UI_PORT``, ``SIGIL_UI_DATA``, ``SIGIL_UI_ACCOUNTS``, ``SIGIL_UI_AUTH``,
``SIGIL_UI_REGISTRATION`` and ``SIGIL_UI_CONFIG``. For the boolean settings, ``1``, ``true``, ``yes`` and ``on`` turn
them on. Any other value turns them off, so ``SIGIL_UI_REGISTRATION=0`` disables registration.

Config file
-----------

``sigil-ui.toml`` is read from beside ``main.py``, or from the working directory when installed. It accepts the keys in
the table above:

.. code-block:: toml

   host = "127.0.0.1"
   port = 8125
   data = "./data"
   accounts = true
   auth = "admin:change-me-please"
   registration = true

The checkout's own ``sigil-ui.toml`` sets ``accounts = true`` and ``auth``. Remove the ``auth`` line once the admin
exists. Keep the file out of version control if it holds a password.
