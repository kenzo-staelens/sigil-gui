Issues and notifications
========================

Each sigil has an issue tracker for developers to talk about it. It needs accounts. With accounts off, every route
below answers 404, and ``GET /api/auth/me`` has ``"issues": false``. It is ``true`` with accounts on.

In the UI there is an **Issues** link in the navbar (``#/issues``: all visible sigils, scoped to all visible, opened by
me, or assigned to me). Each sigil has an Issues tab (``#/sigil/<name>?tab=issues&issue=<n>``), where *Manage labels…*
edits that sigil's label catalogue. Lists show an open-issues link when a sigil has open issues.

Signed-in users get a bell in the navbar with the unread count (``9+`` above 9), and a notifications page at
``#/notifications``.

Storage
-------

Tables ``issues``, ``issue_comments``, ``issue_labels``, ``issue_counters`` and ``notifications`` in
``<data>/.auth.sqlite``.

* Renaming a sigil moves its issues, labels and notifications.
* Deleting a sigil deletes them. Its issue numbers are never handed out again.
* Deleting a user removes their notifications and their name from issue assignees.

Who can do what
---------------

* **Read**: anyone who can view the sigil reads its issues and labels. A sigil you cannot view answers 404 everywhere,
  so issues never reveal it.
* **Open issues and comment**: signed-in viewers.
* **Edit title and body**: the issue author, or the sigil's owner or site admin.
* **Close (plain or resolved), reopen, labels and assignees**: the issue author, or anyone who can edit the sigil.
* **Delete an issue** (with its comments): the issue author, or the sigil's owner or site admin.
* **Edit or delete a comment**: its author, the issue author, or the sigil's owner or site admin.
* **Label catalogue** (colour, description, rename, delete): anyone who can edit the sigil.

Limits and rules
----------------

* Title: 1 to 200 characters, trimmed. Body: 0 to 20000. Comment: 1 to 10000. Markdown is stored raw and never rendered
  by the server.
* At most 5 labels of 1 to 30 characters. Case-insensitive duplicates are dropped.
* At most 5 assignees, each an account that can view the sigil.
* Issue numbers are never reused, not even after the issue is deleted.
* Errors are ``{"error": "..."}`` with 401 (sign in), 403, 404, 409 (label name taken) or 422 (validation).

Mentions and notifications
--------------------------

``@username`` in an issue body or comment, outside code, mentions that account. Only existing accounts that can view the
sigil are notified. At most 10 mentions per text. ``a@b.com`` is not a mention. Nobody is notified about their own
action.

Notifications come from:

* mentions, in an issue body when it is created or edited to add the mention, and in comments
* new assignments
* new comments on issues you authored, are assigned to, or have commented on
* closing (plain or resolved) or reopening an issue you authored or are assigned to

Each user gets one notification per event. The kind is ``mention``, then ``assigned``, ``comment`` or ``state``.

Issue shape
-----------

``{sigil, number, title, body, author, state: "open"|"closed", resolution: ""|"resolved", labels[], assignees[],
created, updated, comments, label_colors, permissions}``

* Lists omit ``body``, and ``comments`` is a count.
* ``label_colors`` maps each label to ``#rrggbb``: the catalogue colour, else a stable default from an 8-colour
  palette.
* The detail has ``comments: [{id, kind, author, body, created, updated, can_edit, can_delete}]``. ``kind`` is
  ``comment``, or a state name for a timeline event. Events are written in the same transaction as the state change.
  They have no body, cannot be edited or deleted, and are not counted in ``comments``.
* ``permissions`` is ``{comment, edit, state, delete}``. ``state`` also covers labels and assignees. ``delete`` is the
  rule that ``DELETE`` checks.

Routes
------

Issues are paged in SQL. ``q`` is a substring match on title, body and labels. Title matches come first, then the most
recently updated.

.. list-table::
   :header-rows: 1
   :widths: 45 55

   * - Route
     - Purpose
   * - ``GET /api/sigils/{name}/issues?state=open|closed&q=&label=&assignee=&page=&per_page=``
     - Page ``{items, total, pages, page, per_page, counts: {open, closed}}``, most recently updated first. ``counts``
       ignore ``state``. ``assignee`` is a username or ``me`` (401 if anonymous).
   * - ``POST /api/sigils/{name}/issues`` ``{title, body?, labels?, assignees?}``
     - 201 and the issue detail. Assignees are checked as in PATCH.
   * - ``GET /api/sigils/{name}/issues/count``
     - ``{open, closed}``.
   * - ``GET /api/sigils/{name}/assignable?q=``
     - Up to 10 usernames starting with ``q``, case-insensitive. These are users who can edit the sigil, or participants
       who can still view it (401 if anonymous).
   * - ``GET /api/sigils/{name}/issues/{n}``
     - The issue detail.
   * - ``PATCH /api/sigils/{name}/issues/{n}`` ``{title?, body?, labels?, assignees?, state?}``
     - The issue detail. ``state`` is open or closed. ``resolution`` is ``"resolved"`` and goes only with state closed
       (422 otherwise). Leave it out for a plain close. Reopening clears it. ``assignees`` replaces the list: at most 5,
       each must be able to view the sigil (422 otherwise). Needs ``permissions.state``.
   * - ``DELETE /api/sigils/{name}/issues/{n}``
     - ``{ok: true}``. Also deletes its comments and notifications.
   * - ``POST /api/sigils/{name}/issues/{n}/comments`` ``{body}``
     - 201 and the issue detail.
   * - ``PATCH /api/sigils/{name}/issues/{n}/comments/{id}`` ``{body}``
     - The issue detail.
   * - ``DELETE /api/sigils/{name}/issues/{n}/comments/{id}``
     - The issue detail.
   * - ``GET /api/issues?scope=mine|all-visible&q=&state=&label=&assignee=&page=&per_page=``
     - Same page shape, across the sigils you can see in lists. Hidden and link-only sigils are excluded. ``mine`` means
       authored by you (401 if anonymous).
   * - ``GET /api/sigils/{name}/labels``
     - ``[{name, color, description, count_open, can_edit}]``: the catalogue entries plus labels used on issues, sorted by
       name.
   * - ``PUT /api/sigils/{name}/labels/{label}`` ``{color?, description?}``
     - 200 and the label. ``color`` is ``#rrggbb`` (null for the default). Description is at most 100 characters.
       401 or 403 without sign-in or edit right.
   * - ``PATCH /api/sigils/{name}/labels/{label}`` ``{name}``
     - 200 and the renamed label. Applies to every issue of the sigil. 409 when another label has that name
       (case-insensitive).
   * - ``DELETE /api/sigils/{name}/labels/{label}``
     - ``{ok: true}``. Removes the label from every issue of the sigil.
   * - ``GET /api/notifications?unread=1&page=&per_page=``
     - ``{items, total, pages, page, unread}``, newest first. Item:
       ``{id, kind: mention|assigned|comment|state, sigil, number, actor, title, excerpt, created, read}``. ``excerpt``
       is the first 120 characters of the triggering text, empty for state changes. ``unread`` is the total unread.
   * - ``GET /api/notifications/count``
     - ``{unread}``.
   * - ``POST /api/notifications/read`` ``{ids: [...]}`` or ``{all: true}``
     - ``{ok: true, unread}``.

Notifications use the session cookie, as ``/api/account`` does. Access tokens and basic auth get 401. Sigils you can no
longer view are left out.

``GET /api/search`` items also carry ``open_issues`` (an integer) when accounts are on.
