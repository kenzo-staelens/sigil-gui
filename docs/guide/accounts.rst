Accounts and sharing
====================

Accounts are off by default: one trusted user, bound to localhost. ``--auth USER:PASSWORD`` (or ``SIGIL_UI_AUTH``)
turns them on and creates that admin if there are no accounts yet. ``--accounts`` turns them on for an existing account
database at ``<data>/.auth.sqlite``. All settings are in :doc:`../reference/configuration`.

Roles
-----

* **Site admins** run the product. They see all accounts, every team and every sigil, under *Admin*.
* **Registration** lets anyone create an account. Turn it off with ``registration = false``, ``--no-registration`` or
  ``SIGIL_UI_REGISTRATION=0``. Admins can still create accounts.

Team roles are in :doc:`teams`.

Sharing levels
--------------

A new sigil is private to its creator, or team-owned when it is created for a team. Owners and site admins choose the
level in the sigil's *Settings*:

* **private**: only the owner.
* **team**: one of your own teams. Its members can edit.
* **global**: anyone, without sign-in, read only.

A share link is separate from these levels.

Sigils that existed before accounts were turned on are private (admins only) until someone shares them differently.
A sigil you may only view opens read only: every control that would change it is disabled.

Link sharing
------------

A secret link gives read-only access without an account. Links are never listed.

**Hidden** sigils are left out of lists, the graph and the registry index. Whoever is otherwise allowed can still open
them by name.

Sigil clients that use ``/registry`` can send HTTP basic auth, or ``?token=<link token>`` for a link-shared sigil.

Sessions, passwords and settings
--------------------------------

* Passwords are scrypt-hashed. Sessions are random tokens in an ``HttpOnly; SameSite=Strict`` cookie. Repeated failed
  logins are throttled.
* Traffic is not encrypted. When the server is exposed, put https in front of it, through a reverse proxy that sends
  ``X-Forwarded-Proto``.
* Account settings are at ``#/account``, opened from your name. The panels are preferences (theme, default sharing
  level, default collection, ``rich_rows``), password, active sessions, read-only access tokens for sigil clients, a
  profile picture, a zip of all your sigils, and the *Danger zone* panel.
* ``GET /api/account`` only reads. Its preferences are the saved ones with defaults filled in. ``PUT
  /api/account/preferences`` is the only write.

Profile picture
---------------

PNG, 16 to 512 px per side, at most 256 KiB. The browser crops it to 256 px.

* ``PUT`` and ``DELETE /api/account/avatar``: session cookie only.
* ``GET /api/users/{name}/avatar``: signed-in users only. The response is ``nosniff`` with ``private, max-age=60``.

Each render requests the picture, so a user without one gets a 404 on every render (cached for 60 seconds). A
``has_avatar`` flag in the user payload would avoid that.

.. _reset-admin:

Password reset
--------------

There is no email. An admin clicks *Reset link* on another user's row. That calls
``POST /api/admin/users/{name}/reset``, which returns 201 with ``{token, expires_at, path}``. ``path`` is
``/#/reset?token=...``.

* The link works once, for 24 hours. It is stored hashed, and a new link replaces the old one.
* Redeeming it with ``POST /api/auth/reset`` (``{token, password}``) sets the password and signs the account out
  everywhere. It does not sign you in.
* A disabled account gets 409.
* The sign-in page says "Forgot your password?".

Locked-out admin
----------------

No server is needed:

.. code-block:: bash

   python3 main.py --accounts --reset-admin <username>

This sets a new random password for that existing admin and prints it once to stdout. It also ends the admin's
sessions and access tokens, then exits 0. With accounts off, for an unknown user, or for someone who is not an admin, it
exits 1 and prints the reason to stderr.

The command reads ``<data>/.auth.sqlite`` directly. Stop the server first if one is running on that data.

Delete account
--------------

*Danger zone* in ``#/account``, or ``DELETE /api/account`` with ``{password}`` (session cookie only).

* 409 while you own a team or are the last admin.
* Sigils stay. Personal sigils lose their owner, and admins still see them. Team-owned sigils keep their team.
* Sessions, tokens and preferences are removed.
* The username is retired, also when an admin deletes the account. It cannot be registered again. Issues keep the
  name as author.
