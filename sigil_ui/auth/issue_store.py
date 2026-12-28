"""Issues, comments, labels and numbering, per sigil (by root name). Mixed into AuthStore, which provides ``_db()``.

Kept in the account database so renaming or deleting a sigil's sharing record (``rename_meta`` / ``delete_meta``)
moves or removes its issues in the same transaction. Lists are paged in sql. Sigil lists and the author/assignee
filters are one json array bound as a single parameter (``json_each``): no per-query variable limit.
Label matching uses sql ``lower`` (ascii only).
"""

import hashlib
import json
import sqlite3
import time
from dataclasses import dataclass

from .account_store import iso

# issues.resolution: 'resolved' on a closed issue, else ''. issue_comments.kind: 'comment', or a timeline event (the state
# the issue moved to: open or closed); issue_comments.resolution is set on events only ('resolved' when closed as resolved).
ISSUE_SCHEMA = """
create table if not exists issues (sigil text not null, number integer not null, title text not null,
  body text not null default '', author text not null, state text not null default 'open',
  resolution text not null default '',
  labels text not null default '[]', assignees text not null default '[]',
  created real not null, updated real not null, primary key (sigil, number));
create table if not exists issue_comments (id integer primary key autoincrement, sigil text not null,
  number integer not null, author text not null, body text not null, created real not null, updated real not null,
  kind text not null default 'comment', resolution text not null default '');
create index if not exists issue_comments_by_issue on issue_comments (sigil, number);
create table if not exists issue_counters (sigil text primary key, last integer not null);
create table if not exists issue_labels (sigil text not null, name text not null collate nocase, color text,
  description text not null default '', primary key (sigil, name));
"""

LABEL_PALETTE = ('#d73a4a', '#0075ca', '#0e8a16', '#e4e669', '#a2eeef', '#7057ff', '#d876e3', '#fbca04')

_COLUMNS = 'i.sigil, i.number, i.title, i.author, i.state, i.resolution, i.labels, i.assignees, i.created, i.updated'
_COMMENT_COUNT = ("(select count(*) from issue_comments c where c.sigil = i.sigil and c.number = i.number "
                  "and c.kind = 'comment')")
_LIST_SQL = f'select i.*, {_COMMENT_COUNT} as comment_count from issues i order by i.updated desc, i.number desc'


@dataclass(frozen=True)
class IssueQuery:
    """What a list shows. ``sigils`` None means every sigil; ``author`` and ``assignee`` are exact usernames."""

    sigils: list[str] | None = None
    author: str | None = None
    state: str | None = None
    text: str = ''
    label: str = ''
    assignee: str | None = None
    page: int = 1
    per_page: int = 20


def default_label_color(name: str) -> str:
    """Stable colour for a label without a catalogue colour (case-insensitive name, fixed palette)."""
    return LABEL_PALETTE[hashlib.sha256(name.lower().encode()).digest()[0] % len(LABEL_PALETTE)]


def colour_map(stored: dict[tuple[str, str], str], sigil: str, labels: list[str]) -> dict[str, str]:
    """``{label: colour}`` for one issue's labels; ``stored`` is ``IssueStoreMixin.label_colors`` output."""
    return {label: stored.get((sigil, label.lower())) or default_label_color(label) for label in labels}


def _issue(row: sqlite3.Row) -> dict:
    return {'sigil': row['sigil'], 'number': row['number'], 'title': row['title'], 'body': row['body'],
            'author': row['author'], 'state': row['state'], 'resolution': row['resolution'], 'labels': json.loads(row['labels']),
            'assignees': json.loads(row['assignees']), 'created': iso(row['created']), 'updated': iso(row['updated'])}


def _row(row: sqlite3.Row) -> dict:
    """A list item: the issue without its body; ``comments`` is a count."""
    return {'sigil': row['sigil'], 'number': row['number'], 'title': row['title'], 'author': row['author'],
            'state': row['state'], 'resolution': row['resolution'], 'labels': json.loads(row['labels']),
            'assignees': json.loads(row['assignees']), 'created': iso(row['created']), 'updated': iso(row['updated']),
            'comments': row['comment_count']}


def _comment(row: sqlite3.Row) -> dict:
    return {'id': row['id'], 'kind': row['kind'], 'resolution': row['resolution'], 'author': row['author'],
            'body': row['body'], 'created': iso(row['created']), 'updated': iso(row['updated'])}


def _like(text: str) -> str:
    escaped = text.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
    return f'%{escaped}%'


def _where(query: IssueQuery) -> tuple[str, list]:
    clauses: list[str] = []
    params: list = []
    if query.sigils is not None:
        clauses.append('i.sigil in (select value from json_each(?))')
        params.append(json.dumps(query.sigils))
    if query.author is not None:
        clauses.append('i.author = ?')
        params.append(query.author)
    if query.assignee is not None:
        clauses.append('exists (select 1 from json_each(i.assignees) where value = ?)')
        params.append(query.assignee)
    if query.label:
        clauses.append('exists (select 1 from json_each(i.labels) where lower(value) = ?)')
        params.append(query.label.lower())
    if query.text:
        like = _like(query.text)
        clauses.append("(i.title like ? escape '\\' or i.body like ? escape '\\' "
                       "or exists (select 1 from json_each(i.labels) where value like ? escape '\\'))")
        params += [like, like, like]
    return ' and '.join(clauses) or '1 = 1', params


def _unassign(db: sqlite3.Connection, user: str) -> None:
    """Drop ``user`` from the assignees of every issue (called when the account is deleted)."""
    db.execute('update issues set assignees = (select json_group_array(value) from json_each(assignees) where value != ?) '
               'where exists (select 1 from json_each(assignees) where value = ?)', (user, user))


def _counts(db: sqlite3.Connection, where: str, params: tuple) -> dict[str, int]:
    """Issue count per state (``where`` filters the issues, alias ``i``)."""
    counts = {'open': 0, 'closed': 0}
    for row in db.execute(f'select i.state, count(*) as n from issues i where {where} group by i.state', params):  # noqa: S608
        counts[row['state']] = row['n']
    return counts


def _relabel(db: sqlite3.Connection, sigil: str, old: str, new: str | None) -> None:
    """Replace label ``old`` (case-insensitive) by ``new`` on every issue of ``sigil``; ``new`` None drops it."""
    rows = db.execute('select number, labels from issues i where sigil = ? and '
                      'exists (select 1 from json_each(i.labels) where lower(value) = ?)',
                      (sigil, old.lower())).fetchall()
    for row in rows:
        labels, seen = [], set()
        for label in json.loads(row['labels']):
            if label.lower() == old.lower():
                if new is None:
                    continue
                label = new
            if label.lower() not in seen:
                seen.add(label.lower())
                labels.append(label)
        db.execute('update issues set labels = ? where sigil = ? and number = ?',
                   (json.dumps(labels), sigil, row['number']))


class IssueStoreMixin:
    def issues(self, sigils: set[str] | None = None) -> list[dict]:
        """Issues (with ``comments`` = count), most recently updated first; only those of ``sigils`` when given."""
        with self._db() as db:
            rows = db.execute(_LIST_SQL).fetchall()
        return [{**_issue(r), 'comments': r['comment_count']} for r in rows if sigils is None or r['sigil'] in sigils]

    def issue_sigils(self) -> list[str]:
        """Sigil names that have at least one issue."""
        with self._db() as db:
            return [r['sigil'] for r in db.execute('select distinct sigil from issues order by sigil')]

    def issue_page(self, query: IssueQuery) -> dict:
        """One page of list items plus counts per state (counts ignore ``state``). Title matches rank first."""
        where, params = _where(query)
        order, order_params = 'i.updated desc, i.number desc', []
        if query.text:
            order, order_params = f"(i.title like ? escape '\\') desc, {order}", [_like(query.text)]
        state_sql, state_params = ('and i.state = ?', [query.state]) if query.state else ('', [])
        with self._db() as db:
            counts = _counts(db, where, tuple(params))
            total = counts[query.state] if query.state else sum(counts.values())
            pages = max(1, -(-total // query.per_page))
            page = min(max(query.page, 1), pages)
            rows = db.execute(
                f'select {_COLUMNS}, {_COMMENT_COUNT} as comment_count from issues i where {where} {state_sql} '
                f'order by {order} limit ? offset ?',
                [*params, *state_params, *order_params, query.per_page, (page - 1) * query.per_page]).fetchall()
        return {'items': [_row(r) for r in rows], 'total': total, 'pages': pages, 'page': page, 'counts': counts}

    def state_counts(self, sigil: str) -> dict[str, int]:
        with self._db() as db:
            return _counts(db, 'i.sigil = ?', (sigil,))

    def issue(self, sigil: str, number: int) -> dict | None:
        """One issue with its ``comments`` list (oldest first, timeline events included: ``kind`` tells them apart), or None."""
        with self._db() as db:
            row = db.execute('select * from issues where sigil = ? and number = ?', (sigil, number)).fetchone()
            if row is None:
                return None
            comments = db.execute('select * from issue_comments where sigil = ? and number = ? order by id',
                                  (sigil, number)).fetchall()
        return {**_issue(row), 'comments': [_comment(c) for c in comments]}

    def issue_counts(self, sigils: list[str]) -> dict[str, int]:
        """Open issue count per sigil (sigils without open issues are 0)."""
        with self._db() as db:
            rows = db.execute("select sigil, count(*) as n from issues where state = 'open' "
                              'and sigil in (select value from json_each(?)) group by sigil', (json.dumps(sigils),)).fetchall()
        counts = {r['sigil']: r['n'] for r in rows}
        return {name: counts.get(name, 0) for name in sigils}

    def issue_participants(self, sigil: str) -> set[str]:
        """Everyone who authored, commented on or is assigned to an issue of ``sigil``."""
        with self._db() as db:
            rows = db.execute('select author as name from issues where sigil = ? '
                              "union select author from issue_comments where sigil = ? and kind = 'comment' "
                              'union select j.value from issues i, json_each(i.assignees) j where i.sigil = ?',
                              (sigil, sigil, sigil)).fetchall()
        return {r['name'] for r in rows}

    def add_issue(self, sigil: str, author: str, title: str, body: str, labels: list[str], assignees: list[str]) -> int:
        now = time.time()
        with self._db() as db:  # the counter outlives deleted issues: a number is never handed out twice
            db.execute('insert or ignore into issue_counters (sigil, last) '
                       'select ?, coalesce(max(number), 0) from issues where sigil = ?', (sigil, sigil))
            number = db.execute('update issue_counters set last = last + 1 where sigil = ? returning last',
                                (sigil,)).fetchone()[0]
            db.execute('insert into issues (sigil, number, title, body, author, labels, assignees, created, updated) '
                       'values (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                       (sigil, number, title, body, author, json.dumps(labels), json.dumps(assignees), now, now))
        return number

    def update_issue(self, sigil: str, number: int, changes: dict, actor: str) -> None:
        """``changes`` keys: title, body, labels and assignees (lists), and state with resolution (both or neither).

        A real change of state or resolution also writes a timeline event (kind = the new state, resolution) by ``actor``,
        in the same transaction.
        """
        stored = {k: json.dumps(v) if k in ('labels', 'assignees') else v for k, v in changes.items()}
        sets = ', '.join(f'{column} = ?' for column in stored)
        now = time.time()
        with self._db() as db:
            if 'state' in changes:
                resolution = changes.get('resolution', '')
                before = db.execute('select state, resolution from issues where sigil = ? and number = ?',
                                    (sigil, number)).fetchone()
                if before and (before['state'], before['resolution']) != (changes['state'], resolution):
                    db.execute("insert into issue_comments (sigil, number, author, body, kind, resolution, created, updated) "
                               "values (?, ?, ?, '', ?, ?, ?, ?)", (sigil, number, actor, changes['state'], resolution, now, now))
            db.execute(f'update issues set {sets}, updated = ? where sigil = ? and number = ?',  # noqa: S608 (constant keys)
                       (*stored.values(), now, sigil, number))

    def delete_issue(self, sigil: str, number: int) -> None:
        with self._db() as db:
            db.execute('delete from issue_comments where sigil = ? and number = ?', (sigil, number))
            db.execute('delete from notifications where sigil = ? and number = ?', (sigil, number))
            db.execute('delete from issues where sigil = ? and number = ?', (sigil, number))

    def add_comment(self, sigil: str, number: int, author: str, body: str) -> int:
        now = time.time()
        with self._db() as db:
            db.execute('update issues set updated = ? where sigil = ? and number = ?', (now, sigil, number))
            return db.execute('insert into issue_comments (sigil, number, author, body, created, updated) '
                              'values (?, ?, ?, ?, ?, ?)', (sigil, number, author, body, now, now)).lastrowid

    def comment(self, sigil: str, number: int, comment_id: int) -> dict | None:
        with self._db() as db:
            row = db.execute('select * from issue_comments where id = ? and sigil = ? and number = ?',
                             (comment_id, sigil, number)).fetchone()
        return _comment(row) if row else None

    def update_comment(self, comment_id: int, body: str) -> None:
        with self._db() as db:
            db.execute('update issue_comments set body = ?, updated = ? where id = ?', (body, time.time(), comment_id))

    def delete_comment(self, comment_id: int) -> None:
        with self._db() as db:
            db.execute('delete from issue_comments where id = ?', (comment_id,))

    # -- label catalogue ----------------------------------------------------------
    def label_catalog(self, sigil: str) -> dict[str, dict]:
        """Catalogue entries of a sigil keyed by lower-case name: {name, color (or None), description}."""
        with self._db() as db:
            rows = db.execute('select name, color, description from issue_labels where sigil = ?', (sigil,)).fetchall()
        return {r['name'].lower(): {'name': r['name'], 'color': r['color'], 'description': r['description']} for r in rows}

    def label_usage(self, sigil: str) -> dict[str, dict]:
        """Labels used on issues of a sigil keyed by lower-case name: {name (first spelling seen), open (count)}."""
        with self._db() as db:
            rows = db.execute('select j.value as name, i.state from issues i, json_each(i.labels) j '
                              'where i.sigil = ?', (sigil,)).fetchall()
        usage: dict[str, dict] = {}
        for row in rows:
            entry = usage.setdefault(row['name'].lower(), {'name': row['name'], 'open': 0})
            entry['open'] += row['state'] == 'open'
        return usage

    def label_colors(self, sigils: list[str]) -> dict[tuple[str, str], str]:
        """Catalogue colours (only where one is set) keyed by (sigil, lower-case name)."""
        with self._db() as db:
            rows = db.execute('select sigil, name, color from issue_labels where color is not null '
                              'and sigil in (select value from json_each(?))', (json.dumps(sigils),)).fetchall()
        return {(r['sigil'], r['name'].lower()): r['color'] for r in rows}

    def put_label(self, sigil: str, name: str, color: str | None, description: str) -> None:
        with self._db() as db:
            db.execute('insert into issue_labels (sigil, name, color, description) values (?, ?, ?, ?) '
                       'on conflict (sigil, name) do update set color = excluded.color, description = excluded.description',
                       (sigil, name, color, description))

    def rename_label(self, sigil: str, old: str, new: str) -> None:
        with self._db() as db:
            kept = db.execute('select color, description from issue_labels where sigil = ? and name = ?',
                              (sigil, old)).fetchone()
            db.execute('delete from issue_labels where sigil = ? and name = ?', (sigil, old))
            db.execute('insert into issue_labels (sigil, name, color, description) values (?, ?, ?, ?)',
                       (sigil, new, kept['color'] if kept else None, kept['description'] if kept else ''))
            _relabel(db, sigil, old, new)

    def delete_label(self, sigil: str, name: str) -> None:
        with self._db() as db:
            db.execute('delete from issue_labels where sigil = ? and name = ?', (sigil, name))
            _relabel(db, sigil, name, None)
