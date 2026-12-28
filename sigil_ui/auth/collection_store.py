"""Collections: owned by a user or a team, nested up to MAX_DEPTH levels, a sigil in at most one. Mixed into AuthStore.

A collection is a label only: it never changes sigil visibility. The tables live in the account database so that
sigil renames and deletes (``rename_meta`` / ``delete_meta``) move or drop assignments in the same transaction.
Foreign keys are off, so deletes are enforced here.
"""

import json
import logging
import sqlite3
import time
from pathlib import Path
from typing import Final

from sigil_ui.errors import AppError, conflict, invalid, not_found

_logger = logging.getLogger(__name__)

MAX_NAME_LENGTH = 60
MAX_DESCRIPTION_LENGTH = 500
MAX_DEPTH = 5

COLLECTION_SCHEMA = """
create table if not exists collections (
  id integer primary key autoincrement, name text not null,
  parent_id integer references collections(id),
  owner_user text, owner_team integer,
  description text not null default '', created real not null,
  check ((owner_user is null) <> (owner_team is null)));
create unique index if not exists collections_sibling on collections
  (coalesce(owner_user,''), coalesce(owner_team,0), coalesce(parent_id,0), lower(name));
create index if not exists collections_parent on collections(parent_id);
create table if not exists sigil_collection (
  sigil text primary key, collection_id integer not null);
create index if not exists sigil_collection_c on sigil_collection(collection_id);
"""

_SELECT = ('select c.id, c.name, c.parent_id, c.owner_user, c.owner_team, c.description, t.name as team_name '
           'from collections c left join teams t on t.id = c.owner_team')
_CHAIN_SQL = """with recursive up(id, name, parent_id, n) as (
  select id, name, parent_id, 0 from collections where id = ?
  union all select c.id, c.name, c.parent_id, up.n + 1 from collections c join up on c.id = up.parent_id)
select id, name, n from up order by n desc"""  # root first; includes the collection itself
_TREE_SQL = """with recursive tree(id, lvl) as (
  select id, 0 from collections where id = ?
  union all select c.id, t.lvl + 1 from collections c join tree t on c.parent_id = t.id)"""  # the subtree, lvl = depth below


class _Unset:
    """Type of ``UNSET``: an argument that was not sent, as opposed to an explicit None."""


UNSET: Final = _Unset()


class CollectionNotEmpty(AppError):
    """409 for a delete that would drop sub-collections or sigil assignments; ``cascade`` removes them."""

    def __init__(self, children: int, sigils: int):
        super().__init__(409, f'collection has {children} sub-collections and {sigils} sigils: delete with cascade')
        self.children = children
        self.sigils = sigils


def _clean_name(value: object) -> str:
    if not isinstance(value, str):
        raise invalid('name must be text')
    name = ' '.join(value.split())
    if not 1 <= len(name) <= MAX_NAME_LENGTH:
        raise invalid(f'name must be 1 to {MAX_NAME_LENGTH} characters')
    return name


def _clean_description(value: object) -> str:
    if not isinstance(value, str) or len(value) > MAX_DESCRIPTION_LENGTH:
        raise invalid(f'description must be text of at most {MAX_DESCRIPTION_LENGTH} characters')
    return value


def _find(db: sqlite3.Connection, collection_id: int) -> sqlite3.Row:
    row = db.execute(f'{_SELECT} where c.id = ?', (collection_id,)).fetchone()
    if row is None:
        raise not_found('collection')
    return row


def _chain(db: sqlite3.Connection, collection_id: int) -> list[sqlite3.Row]:
    return db.execute(_CHAIN_SQL, (collection_id,)).fetchall()


def _item(row: sqlite3.Row, depth: int) -> dict:
    owner = ({'type': 'user', 'id': row['owner_user'], 'name': row['owner_user']} if row['owner_user'] is not None
             else {'type': 'team', 'id': row['owner_team'], 'name': row['team_name']})
    return {'id': row['id'], 'name': row['name'], 'parent_id': row['parent_id'], 'owner': owner,
            'description': row['description'], 'depth': depth}


def _tree_order(rows: list[sqlite3.Row]) -> list[tuple[sqlite3.Row, int]]:
    """Rows in tree order (siblings by name), each with its depth (root = 1)."""
    ids = {r['id'] for r in rows}
    kids: dict[int | None, list[sqlite3.Row]] = {}
    for row in sorted(rows, key=lambda r: r['name'].lower()):
        kids.setdefault(row['parent_id'] if row['parent_id'] in ids else None, []).append(row)
    ordered: list[tuple[sqlite3.Row, int]] = []
    stack = [(row, 1) for row in reversed(kids.get(None, []))]
    while stack:
        row, depth = stack.pop()
        ordered.append((row, depth))
        stack.extend((child, depth + 1) for child in reversed(kids.get(row['id'], [])))
    return ordered


def _insert(db: sqlite3.Connection, name: str, parent_id: int | None, owner_user: str | None,
            owner_team: int | None, description: str) -> int:
    try:
        return db.execute('insert into collections (name, parent_id, owner_user, owner_team, description, created) '
                          'values (?, ?, ?, ?, ?, ?)',
                          (name, parent_id, owner_user, owner_team, description, time.time())).lastrowid
    except sqlite3.IntegrityError as e:
        raise conflict(f'a collection named {name!r} already exists here') from e


def _check_move(db: sqlite3.Connection, row: sqlite3.Row, new_parent: int | None) -> None:
    """A collection (with its subtree) may move under a collection of the same owner, if no level goes past MAX_DEPTH."""
    if new_parent is None:
        parent_depth = 0
    else:
        parent = _find(db, new_parent)
        if (parent['owner_user'], parent['owner_team']) != (row['owner_user'], row['owner_team']):
            raise invalid('a collection can only move under a collection with the same owner')
        ancestors = _chain(db, new_parent)
        if any(a['id'] == row['id'] for a in ancestors):
            raise invalid('cannot move a collection into itself')
        parent_depth = len(ancestors)
    height = db.execute(f'{_TREE_SQL} select max(lvl) from tree', (row['id'],)).fetchone()[0]
    if parent_depth + 1 + height > MAX_DEPTH:
        raise invalid(f'too deep (max {MAX_DEPTH} levels)')


class CollectionStoreMixin:
    # -- collections -------------------------------------------------------
    def collections(self, user: str | None, team_ids: frozenset[int], is_admin: bool) -> list[dict]:
        """Collections the actor may view (all, for a site admin), in tree order with ``depth`` (root = 1)."""
        with self._db() as db:
            rows = db.execute(f'{_SELECT} where ? or c.owner_user = ? or c.owner_team in (select value from json_each(?))',
                              (int(is_admin), user, json.dumps(sorted(team_ids)))).fetchall()
        return [_item(row, depth) for row, depth in _tree_order(rows)]

    def collection(self, collection_id: int) -> dict:
        with self._db() as db:
            row = _find(db, collection_id)
            depth = len(_chain(db, collection_id))
        return _item(row, depth)

    def collection_ancestors(self, collection_id: int) -> list[dict]:
        """The collection and its ancestors, root first: ``[{id, name}]``."""
        with self._db() as db:
            _find(db, collection_id)
            chain = _chain(db, collection_id)
        return [{'id': r['id'], 'name': r['name']} for r in chain]

    def add_collection(self, name: str, parent_id: int | None, owner_user: str | None, owner_team: int | None,
                       description: str = '') -> int:
        name = _clean_name(name)
        description = _clean_description(description)
        if (owner_user is None) == (owner_team is None):
            raise invalid('a collection has exactly one owner: a user or a team')
        with self._db() as db:
            if parent_id is None:
                parent_depth = 0
            else:
                parent = _find(db, parent_id)
                if (parent['owner_user'], parent['owner_team']) != (owner_user, owner_team):
                    raise invalid('a sub-collection has the same owner as its parent')
                parent_depth = len(_chain(db, parent_id))
            if parent_depth + 1 > MAX_DEPTH:
                raise invalid(f'too deep (max {MAX_DEPTH} levels)')
            return _insert(db, name, parent_id, owner_user, owner_team, description)

    def update_collection(self, collection_id: int, *, name: str | _Unset = UNSET,
                          description: str | _Unset = UNSET, parent_id: int | None | _Unset = UNSET) -> None:
        """Only the arguments that are passed change; ``parent_id=None`` moves the collection to the top level."""
        with self._db() as db:
            row = _find(db, collection_id)
            new_parent = row['parent_id'] if parent_id is UNSET else parent_id
            if new_parent != row['parent_id']:
                _check_move(db, row, new_parent)
            new_name = row['name'] if name is UNSET else _clean_name(name)
            new_description = row['description'] if description is UNSET else _clean_description(description)
            try:
                db.execute('update collections set name = ?, description = ?, parent_id = ? where id = ?',
                           (new_name, new_description, new_parent, collection_id))
            except sqlite3.IntegrityError as e:
                raise conflict(f'a collection named {new_name!r} already exists here') from e

    def delete_collection(self, collection_id: int, cascade: bool = False) -> None:
        """Deletes the collection and its subtree when empty, or when ``cascade``; sigils are only unassigned."""
        with self._db() as db:
            _find(db, collection_id)
            ids = json.dumps([r[0] for r in db.execute(f'{_TREE_SQL} select id from tree', (collection_id,))])
            children = db.execute('select count(*) from collections where parent_id = ?', (collection_id,)).fetchone()[0]
            sigils = db.execute('select count(*) from sigil_collection where collection_id in (select value from json_each(?))',
                                (ids,)).fetchone()[0]
            if (children or sigils) and not cascade:
                raise CollectionNotEmpty(children, sigils)
            db.execute('delete from sigil_collection where collection_id in (select value from json_each(?))', (ids,))
            db.execute('delete from collections where id in (select value from json_each(?))', (ids,))

    def _drop_owned_collections(self, db: sqlite3.Connection, column: str, owner: str | int) -> None:
        """Remove every collection of one owner (``owner_user`` or ``owner_team``) and unassign its sigils."""
        db.execute(f'delete from sigil_collection where collection_id in '  # noqa: S608 (constant column names)
                   f'(select id from collections where {column} = ?)', (owner,))
        db.execute(f'delete from collections where {column} = ?', (owner,))  # noqa: S608

    # -- sigil assignment ----------------------------------------------------
    def collection_of_sigils(self) -> dict[str, int]:
        """Sigil name -> collection id, for every assigned sigil."""
        with self._db() as db:
            rows = db.execute('select sigil, collection_id from sigil_collection').fetchall()
        return {r['sigil']: r['collection_id'] for r in rows}

    def set_sigil_collection(self, sigil: str, collection_id: int | None) -> None:
        with self._db() as db:
            if collection_id is None:
                db.execute('delete from sigil_collection where sigil = ?', (sigil,))
            else:
                _find(db, collection_id)
                db.execute('insert or replace into sigil_collection (sigil, collection_id) values (?, ?)',
                           (sigil, collection_id))

    # -- one-time import of the old .collections.json ----------------------------
    def migrate_collections_json(self, path: Path) -> None:
        """Import the old sigil -> group-name file once, as personal root collections. Renamed afterwards, never deleted.

        Owner = the sigil's owner, else (no ownership record at all) the first admin. A sigil with a record but no owner
        was a deleted account's and is skipped. A legacy sigil with no admin to take it keeps the file in place for a retry.
        """
        if not path.is_file():
            return
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError) as e:
            _logger.warning('not migrating unreadable %s: %s', path, e)
            return
        groups = {k: v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}
        on_disk = {p.name for p in path.parent.iterdir() if p.is_dir() and not p.name.startswith('.')}
        metas = self.all_meta()
        unowned = False
        with self._db() as db:
            assigned = {r['sigil'] for r in db.execute('select sigil from sigil_collection')}
            admin = db.execute("select name from users where role = 'admin' order by coalesce(created, 0), name limit 1").fetchone()
            for sigil, group in groups.items():
                name = ' '.join(group.split())[:MAX_NAME_LENGTH]
                if sigil in assigned or sigil not in on_disk or not name:
                    continue
                meta = metas.get(sigil)
                if meta is not None and meta.owner is None:  # a deleted account's sigil (delete_user nulls it): not legacy
                    continue
                owner = meta.owner if meta is not None else (admin['name'] if admin else None)
                if owner is None:
                    _logger.warning('sigil %s has no owner and there is no admin: not migrated', sigil)
                    unowned = True
                    continue
                if meta is None:  # no ownership record at all: a legacy sigil
                    _logger.warning('sigil %s has no owner: migrated to admin %s', sigil, owner)
                root = db.execute('select id from collections where owner_user = ? and parent_id is null '
                                  'and lower(name) = lower(?)', (owner, name)).fetchone()
                collection_id = root['id'] if root else _insert(db, name, None, owner, None, '')
                db.execute('insert into sigil_collection (sigil, collection_id) values (?, ?)', (sigil, collection_id))
        if not unowned:
            path.replace(path.with_name(path.name + '.migrated'))
