Teams and team-owned sigils
===========================

Teams need accounts (see :doc:`accounts`).

Teams
-----

Any account can create a team, and becomes its single **owner**. Roles:

* **Owner**: appoints admins, renames or deletes the team, and transfers ownership. Only the owner promotes admins.
* **Admin**: adds and removes members and viewers.
* **Member**: edits and creates the team's sigils. Members can leave.
* **Viewer** (read only): sees the team's sigils and collections, and opens issues and comments on them. A viewer
  cannot edit, create, fork or import into the team, put sigils in team collections, or share to the team. A site
  admin who is a viewer in a team is not its manager.

An account can be in any number of teams. Older builds read an unknown role as *member*, so after a rollback viewers
can write.

The team page has three panels:

* **Sigils**: the team's sigils, paged. *New sigil* is for members.
* **Collections**: the collection tree, with *Manage collections*.
* **Members**: adding a member searches accounts as you type.

Deleting a team that owns sigils asks who takes them over (see below).

Team-owned sigils
-----------------

Create one with *New sigil*, then *Owner*: Me, or a team you belong to. A team's own *New sigil* preselects that team.
``owner`` stays the creator, which gives the authorship line "Team X · created by Y". The team is ``owner_team``.

* **Who sees it**: with *Private*, team members of any role can view. Every member except a viewer can edit. *Global*
  and share links apply as usual.
* **Who manages it** (settings, visibility, link, hide, rename, delete, move): the team's owner and admins, the creator
  while still a member, and site admins. A viewer manages nothing, even as site admin.
* **Collections**: a team-owned sigil goes into a collection of its own team, or into none. Picking a team collection
  makes the sigil team-owned. A personal collection is refused.
* **Visibility**: a team-owned sigil has no *team* level. Its *Private* means the team's members. Personal sigils with
  the *team* level keep working. Nothing is converted.
* **Hand over**: *Move…* in the settings dialog gives the sigil to a team or a user. Visibility is kept when it goes to
  a user. Moving to a team turns a legacy *team* level sigil private and drops its team shares. The collection is
  unassigned when its owner is not the new owner.
* **Membership changes move nothing**: a team-owned sigil stays with its team when a member leaves.

Scopes
------

``scope=`` on ``/api/search``:

* ``dashboard``: yours, your teams' sigils, and team-level sigils shared with you.
* ``mine``: your personal sigils only.
* ``shared``: team-level sigils of others, and your teams' sigils. Your own team sigils show here too.
* ``explore``: global sigils.

Deleting a team or a user
-------------------------

Deleting a team that owns sigils is refused with 409 until they are handed to a user. Sigils are never deleted, and
they keep their visibility. Deleting a user keeps their team-owned sigils and clears only the creator name.

Routes
------

.. list-table::
   :header-rows: 1
   :widths: 45 55

   * - Route
     - Purpose
   * - ``GET /api/users?q=``
     - Accounts matching ``q``, for the member and owner pickers.
   * - ``GET /api/teams``, ``GET /api/teams/search``, ``GET /api/teams/{id}``
     - Your teams, team search, one team.
   * - ``GET /api/teams/{id}/members``
     - Members and their roles.
   * - ``POST /api/teams``, ``PUT /api/teams/{id}``, ``DELETE /api/teams/{id}``
     - Create, rename, delete. Delete accepts ``?transfer_to=<username>``, which must name an existing user (404
       otherwise). Each team-owned sigil becomes theirs, ``owner_team`` is cleared and visibility is kept. While the
       team owns sigils without a transfer, delete answers 409 with ``{error, sigils}``.
   * - ``POST /api/teams/{id}/members``, ``PUT /api/teams/{id}/members/{user}``, ``DELETE /api/teams/{id}/members/{user}``
     - Add, change role, remove.
   * - ``PUT /api/teams/{id}/owner``
     - Transfer ownership.
   * - ``POST /api/sigils`` ``{name, collection_id?, owner_team?}``
     - 201, private. Owner: ``owner_team`` (403 unless you are a member), else the collection's team, else you. A
       team-owned sigil needs its team's collection or none (422 otherwise). With accounts off, ``owner_team`` is
       ignored.
   * - ``POST /api/sigils/{name}/fork``, ``POST /api/import?owner_team=``
     - Same owner rules as create.
   * - ``GET /api/sigils/{name}/sharing``
     - ``owner`` is ``{type: 'team', id, name}`` or ``{type: 'user', id, name}``, plus ``created_by``.
   * - ``PUT /api/sigils/{name}/sharing``
     - Team-owned: ``visibility`` must be ``private`` or ``public``. ``visibility: 'team'`` or ``team_id`` is 422.
       Ownership is never changed here.
   * - ``GET /api/search?team=<id>``
     - Sigils team-owned by that team. Empty unless you are a member. Combine with ``scope=all``.
   * - ``PUT /api/sigils/{name}/owner`` ``{owner_team}`` or ``{owner}``
     - 200 ``{owner, created_by, collection_cleared}``. Manager only (403). Exactly one key is allowed: both, neither, a
       bad id or the current owner is 422. Unknown team or user is 404. A team hand-over keeps the creator. A user
       hand-over makes that user the creator.

The sigil ``access`` payload (single sigil, list and search items) has ``owner`` (the creator), ``created_by``,
``owner_team`` (``{id, name}`` or null), ``visibility``, ``edit`` and ``manage``.
