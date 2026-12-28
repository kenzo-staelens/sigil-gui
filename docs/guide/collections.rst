Collections
===========

A collection is a tree of folders for sigils. It needs accounts. With accounts off there are none: the UI is hidden,
``/api/collections*`` and ``PUT /api/sigils/{name}/collection`` answer 404, the sigil payload has ``collection: null``,
and ``<data>/.collections.json`` is left alone.

Model
-----

* **Name**: 1 to 60 characters. Whitespace is collapsed, and names are unique among siblings, case-insensitive.
* **Description**: up to 500 characters.
* **Parent**: optional. Five levels at most (top level is 1). A sub-collection has its parent's owner.
* **Owner**: exactly one, a user or a team.
* A sigil is in at most one collection.
* A collection is a label only. It never changes who can see a sigil.

Who can do what
---------------

Rules are in ``sigil_ui/auth/policy.py``.

* **Personal** (owner U): viewed by U and site admins. Create, rename, move, describe and delete: U or a site admin.
  Putting a sigil in needs the same, and the actor must manage that sigil.
* **Team** (team T): viewed by members. Site admins see all. Create, rename, move, describe and delete: the team's owner
  or admin. The team role wins over site admin for members. Putting a sigil in: the team's owner or admin, or a member
  who manages the sigil.
* **Taking a sigil out**: whoever manages the sigil, or whoever manages its collection.
* Moves stay inside the same owner. The owner of an existing collection never changes.
* A collection you cannot view is 404, never 403.

Delete
------

Deleting an empty collection returns 204. Otherwise it returns 409 with ``{error, children, sigils}``. Add
``?cascade=1`` to delete the sub-collections too, which unassigns their sigils.

Storage
-------

Tables ``collections`` and ``sigil_collection`` in ``<data>/.auth.sqlite``. Renaming a sigil moves its assignment.
Deleting a sigil removes it. Deleting a user or a team deletes their collections, and only unassigns their sigils.

Migration from ``.collections.json``
------------------------------------

This runs once, at startup with accounts on:

* Each sigil's name becomes a top-level personal collection of the sigil's owner. An existing one is reused.
* A sigil with no owner goes to the first admin, and a warning is logged.
* Sigils not on disk, and sigils already assigned, are skipped.
* The file is renamed to ``.collections.json.migrated``. It is never deleted. If a sigil has no owner and no admin
  exists, the file stays for a retry.

Behaviour change: names used to be global. Now each owner has their own collections, so two owners with the same name
get two collections.

The per-account ``default_collection`` string preference is dropped. ``default_collection_id`` replaces it, and it is
checked on save (400 if you cannot use that collection).

API
---

.. list-table::
   :header-rows: 1
   :widths: 45 55

   * - Route
     - Purpose
   * - ``GET /api/collections?q=&limit=``
     - ``{items, total}``. ``limit`` is 1 to 200 (default 200), ``q`` matches the name. Items are
       ``{id, name, parent_id, owner, description, depth, can_manage, can_use, sigil_count, subtree_count}`` in tree
       order. Counts cover only sigils the actor can list.
   * - ``GET /api/collections/{id}``
     - One item, plus ``ancestors`` (``[{id, name}]``, root first, ending with itself).
   * - ``POST /api/collections`` ``{name, description?, parent_id?, owner_team?}``
     - 201 and the item. Without ``owner_team`` the owner is you. With ``parent_id`` the owner is the parent's, and
       ``owner_team`` is ignored.
   * - ``PATCH /api/collections/{id}`` ``{name?, description?, parent_id?}``
     - The item. An absent key is unchanged, and ``parent_id: null`` moves it to the top level. 422 for a cycle, too
       deep, another owner or too long. 409 when a sibling has the name.
   * - ``DELETE /api/collections/{id}[?cascade=1]``
     - 204, or 409 ``{error, children, sigils}``.
   * - ``PUT /api/sigils/{name}/collection`` ``{collection_id: int|null}``
     - ``{collection: {id, name, path} | null}``.
   * - ``POST /api/sigils``, ``POST /api/sigils/{name}/fork``
     - Accept ``collection_id`` (int or null). It is checked before the sigil is created.
   * - ``GET /api/search?collection=<id>|__none__&include_sub=0|1&cq=``
     - Sigils in the collection and below. ``include_sub=0`` means direct members only. An unknown or unviewable id
       gives no results. Adds ``collections`` (flat tree with facets) and ``collections_total``. Facets are ``count``
       (direct), ``subtree_count``, ``owner``, and ``context: true`` for ancestors kept only because a ``cq`` match sits
       below them. Capped at 30, roots first. The selected collection and its ancestors are always included.

Sigil payloads carry ``collection`` as ``{id, name, path: "A / B"}``, or null when the viewer cannot see that
collection. ``collection_path`` holds the same path for text search.
