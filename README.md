# sigil-ui

Web UI to manage a repository of [sigil](https://github.com/kenzo-staelens/sigil) projects.

```
python3 main.py [--host 127.0.0.1] [--port 8000] [--data ./data] [--accounts | --auth admin:password] [--config sigil-ui.toml]
python3 main.py --accounts --reset-admin <username>   # new admin password, printed once; then exit
```

Installed: `pip install .` then `sigil-ui <same flags>` (or `python -m sigil_ui`). Without an install, `python3 main.py`
works from this folder: missing dependencies (`sigil-cli`, `pyyaml`) are vendored into `./.deps` on first run
(nothing touches your site-packages). Needs Python 3.11+ and pip once, plus network that first time.

## What it does

- **Repository**: list, create, import/export (zip) and delete sigils. Stored as plain sigil projects under `--data`
  (one folder per sigil, named after its root command, which is how `depends`/`inherit` refer to it).
- **Sigil editor**: command tree as a node graph (drag ports to nest commands or inherit another sigil), inspector
  forms, nested argument/group/mutex editor, manifest, script files, validation.
- **Keys**: `/` focuses the search box; `g` then `s`, `t` or `i` goes to Sigils, Teams or Issues; `?` lists every shortcut.
- **Search and history**: Ctrl+K finds commands, arguments and files; Ctrl+Z / Ctrl+Shift+Z undo and redo edits; "Show arguments"
  adds argument nodes to the command graph; the Code tab edits manifest and commands as yaml.
- **Files**: any file inside a sigil's folders is editable (scripts, data, ...). Python gets a live syntax check; a script can be
  marked as a *helper* (imported by others, not a command; stored as a `# sigil-ui: helper` comment in the file).
- **Dependency graph**: opened from a sigil (*Dependencies*): that sigil with everything it depends on and everything that depends on it (*Show everything* for all); `depends` are edges, draw/delete edges to edit, circular and missing
  dependencies are flagged. `GET /api/graph?focus=<name>` returns only that sigil's neighbourhood (`total` is the whole graph's size; 404 for an unknown or unviewable sigil).
- **Web datasource** (read only, for sigil clients that can't see a local registry):
  `/registry/index.json`, `/registry/<name>/files.json`, `/registry/<name>/<path>`, `/registry/<name>.zip`.
  `sigil_ui/client/web_source.py` is the matching sigil `DataSource` (self-contained, copy it where you need it). Its
  `WebScriptSource` loads a sigil's scripts from the same root (sigil 1.8+), see *Export* for the limits.

## Accounts and sharing

Every flag can also come from `SIGIL_UI_<NAME>` env vars or a `sigil-ui.toml` next to `main.py` (keys `host`, `port`, `data`, `accounts`, `auth`, `registration`; override with `--config`/`SIGIL_UI_CONFIG`). Precedence: flag > env > file > default. Needs Python 3.11+.

Off by default (single trusted user, bind to localhost). `--auth admin:password` (or `SIGIL_UI_AUTH`) turns on sign-in and creates
that admin if there are no accounts yet; `--accounts` turns it on for an existing account database (`<data>/.auth.sqlite`).

- **Roles**: *site admins* run the product (all accounts, every team and sigil, under *Admin*). Anyone can **register** an account
  (turn off with `registration = false` / `--no-registration` / `SIGIL_UI_REGISTRATION=0`; admins can still create accounts).
- **Teams** (*Teams* page): any account can create one and becomes its single **owner**. The owner appoints **team admins**, who add and
  remove members and **viewers**; only the owner promotes admins, renames/deletes the team or transfers ownership. Members can leave. An account
  can be in any number of teams.
  - **Viewer** (read only): sees the team's sigils and collections, opens issues and comments on them. Cannot edit, create, fork or import
    into the team, put sigils in team collections or share to the team. A site admin who is a viewer in the team is not its manager.
    Older builds read an unknown role as *member*: after a rollback, viewers can write.

  The team page has three panels: **Sigils** (the team's sigils, paged; *New sigil* for members), **Collections** (its
  collection tree; *Manage collections*) and **Members**. Deleting a team that owns sigils asks who takes them over (see *Team-owned sigils*).
- A new sigil is **private** to its creator, or **team-owned** when it is created for a team. Owners (and site admins) pick the level in the sigil's
  *Settings*: **private** (only me), **team** (one of your own teams; its members can edit) or **global** (anyone, no sign-in, read only). A share link is separate.
  A team-owned sigil has no *team* level: its *Private* means the team's members. Personal sigils with the *team* level keep working; nothing is converted.
- **Team-owned sigils** (*New sigil* → *Owner*: Me or a team you belong to; a team's *New sigil* preselects that team). `owner` stays the creator
  (authorship: "Team X · created by Y"); the team is `owner_team`.
  - **Who sees it**: *Private* = team members of any role can view; every member but a viewer can edit. *Global* and share links apply as usual.
  - **Who manages** (settings, visibility, link, hide, rename, delete, move): the team's owner and admins, the creator while still a member, and
    site admins. A viewer manages nothing, even as site admin.
  - **Collections**: a team-owned sigil goes into a collection of its own team, or none. Picking a team collection makes the sigil team-owned;
    a personal collection is refused.
  - **Scopes** (`scope=` on `/api/search`): `dashboard` = yours, your teams' sigils, and team-level sigils shared with you; `mine` = your personal
    sigils only; `shared` = team-level sigils of others and your teams' sigils (so your own team sigils show here too); `explore` = global.
  - **Deleting a team** that owns sigils is refused (409) until they are handed to a user; sigils are never deleted and keep their visibility.
    Deleting a user keeps their team-owned sigils and clears only the creator name.
- **Repository list**: searched and paged on the server (tabs *Yours / Shared with you / Explore*, collection tree in the sidebar,
  typo-tolerant search that runs on Enter or the Search button, not per keystroke; the navbar search opens `#/search` for sigils and teams), so it copes with thousands of sigils; *Fork* can put the copy into a collection. Adding a team member searches accounts as you type
  (`GET /api/users?q=`). Your account settings (`#/account`, click your name): preferences (theme, default sharing level and default collection, and `rich_rows`: author, usage and update time in sigil lists, on by default), password, active sessions, read-only access tokens for sigil clients, a profile picture, a zip of all your sigils, *Delete account…* (Danger zone panel). `GET /api/account` only reads: its preferences are the saved ones with defaults filled in, and `PUT /api/account/preferences` is the only write.

- **Link sharing**: a secret link gives read-only access without an account, and is never listed. **Hidden** sigils are left out of
  lists, the graph and the registry index but can still be opened by name by whoever is otherwise allowed.
- Sigils that existed before accounts were turned on are private (admins only) until someone shares them
  differently.
- **Export** (dropdown): the sigil as a zip (built in memory), or *For web*: `main.py` + `web_source.py`, a stub that runs the sigil from this
  server's `/registry` URL (needs sigil 1.8). The sigil must be public. Running it executes the sigil's scripts as downloaded from the server:
  remote code execution by design, so only run sigils from servers you trust. Your whole-account zip spools to a temp file above 8 MB.
- **Fork** copies a sigil you can see under a new name, private and owned by you (or by a team you belong to, via the owner picker). **Settings** (per sigil) holds sharing and deletion.
- Sigils you may only view open read only: every control that would change them is disabled.
- Sigil clients using `/registry` can send HTTP basic auth, or `?token=<link token>` for a link-shared sigil.
- Passwords are scrypt-hashed, sessions are random tokens in an `HttpOnly; SameSite=Strict` cookie, repeated failed logins are
  throttled. Traffic is not encrypted: put https (a reverse proxy sending `X-Forwarded-Proto`) in front when exposing it.
- **Password reset** (no email): an admin clicks *Reset link* on another user's row (`POST /api/admin/users/{name}/reset` → 201
  `{token, expires_at, path}`, `path` = `/#/reset?token=…`). The link works once, for 24 h, is stored hashed, and a new one replaces the
  old. Redeeming it (`POST /api/auth/reset` `{token, password}`) sets the password and signs the account out everywhere; it does not sign
  you in. A disabled account gets 409. The sign-in page says "Forgot your password?".
- **Locked-out admin** (no server needed): `py main.py --accounts --reset-admin <username>` sets a new random password for that existing
  admin, prints it once to stdout, ends its sessions and access tokens, and exits 0. Accounts off, an unknown user or a non-admin exits 1
  with a message on stderr. It reads `<data>/.auth.sqlite` directly, so stop the server first if one is running on that data.
- **Delete account** (*Danger zone* panel, `DELETE /api/account` `{password}`, session cookie only): 409 while you own a team or are the last
  admin. Sigils stay: personal ones lose their owner (admins still see them), team-owned ones keep their team. Sessions, tokens and
  preferences go. The username is retired (also by an admin's delete), so it cannot be registered again; issues keep the name as author.
- **Profile picture**: PNG, 16 to 512 px per side, at most 256 KiB; the browser crops it to 256 px. `PUT` / `DELETE /api/account/avatar`
  (session cookie only), `GET /api/users/{name}/avatar` for signed-in users (`nosniff`, `private, max-age=60`). Each render requests the
  picture, so a user without one answers 404 on every render (cached 60 s). A `has_avatar` flag in the user payload would avoid that.

## Issues (API)

In the UI: an **Issues** link in the navbar (`#/issues`, all visible sigils; scope: all visible, opened by me, assigned to me) and an Issues tab on every sigil (`#/sigil/<name>?tab=issues&issue=<n>`), where "Manage labels…" edits the sigil's label catalogue. Signed-in users get a bell in the navbar with the unread count (`9+` above 9) and a notifications page (`#/notifications`). Lists show an open-issues link when a sigil has open issues.

Per-sigil issue tracker for devs to talk about a sigil. Needs accounts: with accounts off every route below answers 404 and
`GET /api/auth/me` has `"issues": false` (it is `true` with accounts on). Stored in `<data>/.auth.sqlite` (tables `issues`, `issue_comments`, `issue_labels`, `issue_counters`, `notifications`);
renaming a sigil moves its issues, labels and notifications, deleting a sigil deletes them (its issue numbers are never handed out again). Deleting a user removes their notifications and their name from issue assignees.

- **Who**: anyone who can view the sigil reads its issues and labels (a sigil you cannot view answers 404 everywhere, issues never reveal it);
  signed-in viewers open issues and comment. Title/body: issue author or sigil owner/site admin. Close (plain or as resolved), reopen, labels and assignees: issue author
  or anyone who can edit the sigil. Delete an issue (with its comments): issue author or sigil owner/site admin. Edit/delete a comment: its author,
  the issue author or the sigil owner/site admin. Label catalogue (colour, description, rename, delete): anyone who can edit the sigil.
- **Limits**: title 1-200 (trimmed), body 0-20000 and comment 1-10000 (markdown stored raw, never rendered by the server), at most 5 labels of 1-30 characters
  (case-insensitive duplicates dropped), at most 5 assignees (accounts that can view the sigil). Errors: `{"error": "..."}` with 401 (sign in),
  403, 404, 409 (label name taken), 422 (validation).
- **Numbers** are never reused, not even after the issue is deleted.
- **Mentions**: `@username` in an issue body or comment, outside code. Only existing accounts that can view the sigil are notified; at most 10 per text;
  `a@b.com` is not a mention; nobody is notified about their own action.
- **Issue**: `{sigil, number, title, body, author, state: "open"|"closed", resolution: ""|"resolved", labels[], assignees[], created, updated, comments, label_colors, permissions}`.
  Lists omit `body` and `comments` is a count. `label_colors` maps each label to `#rrggbb`: the catalogue colour, else a stable default from an
  8-colour palette. The detail has `comments: [{id, kind, author, body, created, updated, can_edit, can_delete}]`; `kind` is `comment`, or a state name for a timeline event (written by a state change in the same transaction; events have no body, no edit or delete, and are not counted in `comments`) and `permissions: {comment, edit, state, delete}`
  (`state` also covers labels and assignees; `delete` is the rule `DELETE` checks).
- **Lists** are paged in sql. `q` is a substring match on title, body and labels, title matches first, then most recently updated.

| Route | Purpose |
|---|---|
| `GET /api/sigils/{name}/issues?state=open\|closed&q=&label=&assignee=&page=&per_page=` | page `{items, total, pages, page, per_page, counts: {open, closed}}`, most recently updated first; `counts` ignore `state`; `assignee` = a username or `me` (401 if anonymous) |
| `POST /api/sigils/{name}/issues` `{title, body?, labels?, assignees?}` | 201 + issue detail; `assignees` checked as in PATCH |
| `GET /api/sigils/{name}/issues/count` | `{open, closed}` |
| `GET /api/sigils/{name}/assignable?q=` | array of up to 10 usernames starting with `q` (case-insensitive): users who can edit the sigil, or participants who can still view it (401 if anonymous) |
| `GET /api/sigils/{name}/issues/{n}` | issue detail |
| `PATCH /api/sigils/{name}/issues/{n}` `{title?, body?, labels?, assignees?, state?}` | issue detail; `state` is open or closed; `resolution` is `"resolved"` and goes only with state `closed` (422 otherwise; omit it for a plain close; reopening clears it); `assignees` replaces the list (max 5, each must be able to view the sigil, else 422); needs `permissions.state` |
| `DELETE /api/sigils/{name}/issues/{n}` | `{ok: true}`; also deletes its comments and notifications |
| `POST /api/sigils/{name}/issues/{n}/comments` `{body}` | 201 + issue detail |
| `PATCH /api/sigils/{name}/issues/{n}/comments/{id}` `{body}` | issue detail |
| `DELETE /api/sigils/{name}/issues/{n}/comments/{id}` | issue detail |
| `GET /api/issues?scope=mine\|all-visible&q=&state=&label=&assignee=&page=&per_page=` | same page shape across sigils you can see in lists (hidden/link-only sigils excluded); `mine` = authored by you (401 if anonymous) |
| `GET /api/sigils/{name}/labels` | `[{name, color, description, count_open, can_edit}]`: catalogue entries plus labels used on issues, sorted by name; `can_edit` is whether the viewer may write labels |
| `PUT /api/sigils/{name}/labels/{label}` `{color?, description?}` | 200 + the label; `color` is `#rrggbb` (null = default); description at most 100 characters; 401/403 without sign-in or edit right |
| `PATCH /api/sigils/{name}/labels/{label}` `{name}` | 200 + the renamed label; applies to every issue of the sigil; 409 when another label has that name (case-insensitive) |
| `DELETE /api/sigils/{name}/labels/{label}` | `{ok: true}`; removes the label from every issue of the sigil |

Notifications come from mentions (in an issue body when created or edited to add the mention, and in comments), new assignments,
new comments on issues you authored, are assigned to or have commented on, and closing (plain or as resolved) or reopening issues you authored or are assigned to (the actor is not notified).
Each user gets one notification per event (mention, then assigned, comment, state). Nobody is notified about their own action.

| Route | Purpose |
|---|---|
| `GET /api/notifications?unread=1&page=&per_page=` | `{items, total, pages, page, unread}`, newest first; item `{id, kind: mention\|assigned\|comment\|state, sigil, number, actor, title, excerpt, created, read}`; `excerpt` is the first 120 characters of the triggering text (empty for state changes); `unread` is the total unread count |
| `GET /api/notifications/count` | `{unread}` |
| `POST /api/notifications/read` `{ids: [...]}` or `{all: true}` | `{ok: true, unread}` |

Notifications use the session cookie like `/api/account` (access tokens and basic auth get 401). Sigils you can no longer view are left out.

`GET /api/search` items also carry `open_issues` (integer) when accounts are on.

## Collections

A tree of folders for sigils. Needs accounts: with accounts off there are none (the UI is hidden, `/api/collections*` and
`PUT /api/sigils/{name}/collection` answer 404, the sigil payload has `collection: null`, `<data>/.collections.json` is left alone).

- **Model**: name 1-60 characters (whitespace collapsed, unique among siblings, case-insensitive), description up to 500, optional
  parent, exactly one owner (a user or a team). Max 5 levels (top level = 1). A sub-collection has its parent's owner. A sigil is in at
  most one collection. A collection is a label only: it never changes who can see a sigil.
- **Storage**: tables `collections` and `sigil_collection` in `<data>/.auth.sqlite`. Renaming a sigil moves its assignment, deleting a
  sigil removes it, deleting a user or team deletes their collections (sigils are only unassigned).
- **Who** (`auth/policy.py`):
  - Personal (owner U): viewed by U and site admins. Create, rename, move, describe, delete: U or a site admin. Put a sigil in: as
    above, and the actor must manage the sigil (owner or admin).
  - Team (T): viewed by members (site admins see all). Create, rename, move, describe, delete: team owner or admin (team role wins
    over site admin for members). Put a sigil in: team owner/admin, or a member who manages the sigil.
  - Take a sigil out: whoever manages the sigil, or whoever manages its collection.
  - Moves stay inside the same owner; the owner of an existing collection never changes. A collection you cannot view is 404, never 403.
- **Delete**: 204 when empty. Otherwise 409 `{error, children, sigils}`; `?cascade=1` deletes the sub-collections too and unassigns their sigils.
- **Migration** from `<data>/.collections.json`, once, at startup with accounts on: each sigil's name becomes a top-level personal
  collection of the sigil's owner (reused if it exists); a sigil with no owner goes to the first admin (warning logged). Sigils not on
  disk and sigils already assigned are skipped. The file is renamed to `.collections.json.migrated`, never deleted; if a sigil has no
  owner and no admin exists, the file stays for a retry.
  - Behaviour change: names used to be global. Now each owner has their own collections, so two owners with the same name get two.
  - The per-account `default_collection` string preference is dropped; `default_collection_id` replaces it and is checked on save (400 if
    you cannot use that collection).
- **API** (JSON):

| Route | Purpose |
|---|---|
| `GET /api/collections?q=&limit=` | `{items, total}`; `limit` 1-200 (default 200), `q` matches the name. Items: `{id, name, parent_id, owner, description, depth, can_manage, can_use, sigil_count, subtree_count}`, tree order. Counts cover only sigils the actor can list |
| `GET /api/collections/{id}` | one item + `ancestors` (`[{id, name}]`, root first, ending with itself) |
| `POST /api/collections` `{name, description?, parent_id?, owner_team?}` | 201 + item. Without `owner_team` the owner is you; with `parent_id` the parent's owner (`owner_team` ignored) |
| `PATCH /api/collections/{id}` `{name?, description?, parent_id?: int\|null}` | item. Absent key = unchanged; `null` parent = top level. Errors 422 (cycle, depth, other owner, too long), 409 (sibling name taken) |
| `DELETE /api/collections/{id}[?cascade=1]` | 204, or 409 `{error, children, sigils}` |
| `PUT /api/sigils/{name}/collection` `{collection_id: int\|null}` | `{collection: {id, name, path} \| null}` |
| `POST /api/sigils`, `POST /api/sigils/{name}/fork` | accept `collection_id` (int or null); checked before the sigil is created |
| `GET /api/search?collection=<id>\|__none__&include_sub=0\|1&cq=` | sigil results filtered to the collection and below (`include_sub=0`: direct only). Unknown or unviewable id = no results. Adds `collections` (flat tree, facets) and `collections_total`. Facets: `count` (direct), `subtree_count`, `owner`, `context: true` for ancestors kept only because a `cq` match sits below them. Capped at 30, roots first; the selected collection and its ancestors are always included |

Sigil payloads: `collection` is `{id, name, path: "A / B"}` or null (null when the viewer cannot see that collection), and
`collection_path` is the same path for text search.

## Team-owned sigils (API)

Needs accounts. The sigil `access` payload (single sigil, list and search items) has `owner` (the creator), `created_by`, `owner_team`
(`{id, name}` or null), `visibility`, `edit`, `manage`.

| Route | Purpose |
|---|---|
| `POST /api/sigils` `{name, collection_id?, owner_team?}` | 201, private. Owner: `owner_team` (403 unless you are a member) > the collection's team > you. A team-owned sigil needs its team's collection or none (422 otherwise). Accounts off: `owner_team` ignored |
| `POST /api/sigils/{name}/fork`, `POST /api/import?owner_team=` | same owner rules as create |
| `GET /api/sigils/{name}/sharing` | `owner` is `{type: 'team', id, name}` or `{type: 'user', id, name}`; plus `created_by` |
| `PUT /api/sigils/{name}/sharing` | team-owned: `visibility` `private` or `public` only; `visibility: 'team'` or `team_id` is 422. Ownership is never changed here |
| `GET /api/search?team=<id>` | sigils team-owned by that team; empty unless you are a member. Combine with `scope=all` |
| `DELETE /api/teams/{id}[?transfer_to=<username>]` | 204. While the team owns sigils: 409 `{error, sigils}`. `transfer_to` must be an existing user (404 otherwise): each team-owned sigil becomes theirs (`owner`), `owner_team` cleared, visibility kept. Only the team owner (or a site admin) may delete |
| `PUT /api/sigils/{name}/owner` `{owner_team}` or `{owner}` (exactly one) | 200 `{owner, created_by, collection_cleared}`. Hands the sigil to a team or a user (*Move…* in the settings dialog). Manager only (403); the target team needs you as a non-viewer member, or you are a site admin (403). Unknown team or user 404; unviewable sigil 404; both or neither key, a bad id, or the same owner 422. Moving to a team makes a legacy *team* level sigil private and drops its team shares; to a user the visibility is kept. A team hand-over keeps the creator (`created_by`); a user hand-over makes that user the creator. The collection is unassigned when its owner is not the new owner (`collection_cleared`) |

Team membership changes move nothing: a team-owned sigil stays with its team when a member leaves. Deleting a user nulls `owner`
but keeps `owner_team`.

## Nothing is hardcoded per field

The forms are generated from `GET /api/schema`, which is built from sigil's dataclasses (`ParserConfig`,
`Argument`, `ArgumentGroup`) and the signatures of argparse in the running Python. A new sigil field or argparse
option shows up after an upgrade; properties neither knows about are kept and editable under "Other properties".
Cosmetic hints live in `sigil_ui/introspection/overrides.py`; new widget = one file in `static/js/widgets/`.

## Load testing

`loadtests/locustfile.py` drives the JSON API. Start the server with accounts on, then run locust against it:

    python3 main.py --port 8132 --auth admin:change-me-please --data /tmp/load_data
    python3 -m locust -f loadtests/locustfile.py --headless -u 10 -r 5 -t 20s --host http://localhost:8132

`LOAD_USER` / `LOAD_PASSWORD` override the credentials.

Multiple users and mentions: `LOAD_USERS=4` makes the admin create accounts `lt1`..`lt4` at test start, and each simulated user logs in as one of them. Users comment on a shared public sigil (`loadtest-mentions`) mentioning the next account, check that account's notifications and mark them read. Mentions need `LOAD_USERS >= 2`.

## Layout

```
main.py                     entry point (stub, runs sigil_ui/cli.py)
sigil_ui/cli.py             flags, --reset-admin, server start
sigil_ui/__main__.py        python -m sigil_ui
sigil_ui/bootstrap.py       dependency vendoring
sigil_ui/model/             files <-> editable view, paths, yaml
sigil_ui/store/             filesystem store, zip import/export
sigil_ui/introspection/     schema from dataclasses + argparse
sigil_ui/auth/              accounts, sessions, teams, sharing policy (sqlite)
sigil_ui/analysis/          validation via sigil's own parser/resolver/builder, dependency graph
sigil_ui/repository.py      use cases (save with revision check, cycle check, rename)
sigil_ui/web/               http server, router, handlers
sigil_ui/client/            WebSource for sigil clients
sigil_ui/static/            the UI (ES modules, no build step)
tests/                      py -m unittest discover -s tests
```

## Known limits

- Saving re-serialises YAML, so comments and anchors in definition files are lost (the data is preserved).
- The collection manage dialog loads at most 200 collections, with no paging or filter.
- JSON sigils (`manifest.json`) are kept as JSON; the Code tab always shows yaml.
- Renaming a root command rewrites the `depends` and `inherit` entries of every other sigil, whoever owns them.
- Node positions are stored per browser (localStorage), not in the sigil files.
- Accounts: no password reset by email; an admin issues a reset link (see *Accounts and sharing*).
- Web script source: scripts run unsandboxed and are fetched without credentials (public sigils, or `?token=` in the root URL).
