Repository and editor
=====================

The repository is the folder given by ``--data``. Each sigil is one sub-folder, named after its root command. That name
is how ``depends`` and ``inherit`` refer to it.

Sigil list
----------

* Create, import and export (zip), fork and delete sigils. Export offers the zip, or *For web*
  (see :doc:`web-source`).
* The list is searched and paged on the server, so it copes with thousands of sigils. Tabs are *Yours*,
  *Shared with you* and *Explore*; a collection tree sits in the sidebar (see :doc:`collections`).
* Search is typo tolerant and runs on Enter or the Search button, not on each keystroke. The navbar search opens
  ``#/search`` for sigils and teams.
* *Fork* copies a sigil you can see under a new name. The copy is private and owned by you, or by a team you belong
  to (pick it in the owner picker). Fork can put the copy into a collection.
* Each row can show author, usage and update time (preference ``rich_rows``, on by default).
* The whole account can be exported as one zip. Above 8 MB it is spooled to a temp file rather than held in memory.

Editor
------

* The command tree is a node graph. Drag a port to nest a command, or to inherit another sigil. Node positions are
  stored per browser (localStorage), not in the sigil files.
* *Show arguments* adds argument nodes to the graph.
* The inspector forms and the nested argument, group and mutex editor cover every property. The manifest, script
  files and validation sit beside them.
* The Code tab edits the manifest and commands as YAML.
* Ctrl+K finds commands, arguments and files. Ctrl+Z and Ctrl+Shift+Z undo and redo.
* ``/`` focuses the search box. ``g`` then ``s``, ``t`` or ``i`` goes to Sigils, Teams or Issues. ``?`` lists every
  shortcut.

Files
-----

Any file inside a sigil's folders is editable. Python files get a live syntax check. A script can be marked as a
*helper*: imported by other scripts, never a command. The marker is a ``# sigil-ui: helper`` comment in the file.

Forms come from the schema
--------------------------

The forms are generated from ``GET /api/schema``. That is built from sigil's dataclasses (``ParserConfig``,
``Argument``, ``ArgumentGroup``) and from the argparse signatures of the running Python. A new sigil field or argparse
option shows up after an upgrade, with no change here. Properties the UI does not know are kept and editable under
*Other properties*.

Cosmetic hints live in ``sigil_ui/introspection/overrides.py``. A new widget is one file in
``sigil_ui/static/js/widgets/``.

Dependency graph
----------------

Open it from a sigil (*Dependencies*). It shows that sigil, everything it depends on, and everything that depends on
it. *Show everything* shows the whole graph. ``depends`` entries are edges: draw or delete an edge to edit them.
Circular and missing dependencies are flagged.

``GET /api/graph?focus=<name>`` returns only that neighbourhood. ``total`` is the size of the whole graph. An unknown
or unviewable sigil gets 404.
