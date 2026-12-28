"""Notifications: who should hear about an issue event. Mixed into AuthStore, which provides ``_db()``.

Rows are written by issue_handlers (mention, assigned, comment, state). They follow their issue: a sigil rename
moves them, deleting a sigil or an issue removes them (store.py, issue_store.py).
"""

import json
import sqlite3
import time

from .account_store import iso

NOTIFICATION_SCHEMA = """
create table if not exists notifications (id integer primary key autoincrement, user text not null,
  kind text not null, sigil text not null, number integer not null, actor text not null,
  excerpt text not null default '', created real not null, read integer not null default 0);
create index if not exists notifications_by_user on notifications (user, created);
"""


def _item(row: sqlite3.Row) -> dict:
    return {'id': row['id'], 'kind': row['kind'], 'sigil': row['sigil'], 'number': row['number'],
            'actor': row['actor'], 'title': row['title'], 'excerpt': row['excerpt'],
            'created': iso(row['created']), 'read': bool(row['read'])}


class NotificationStoreMixin:
    def add_notifications(self, rows: list[tuple[str, str, str, int, str, str]]) -> None:
        """Rows of (user, kind, sigil, issue number, actor, excerpt)."""
        if not rows:
            return
        now = time.time()
        with self._db() as db:
            db.executemany('insert into notifications (user, kind, sigil, number, actor, excerpt, created) '
                           'values (?, ?, ?, ?, ?, ?, ?)', [(*row, now) for row in rows])

    def notified_sigils(self, user: str) -> list[str]:
        """Sigils that have notifications for ``user`` (whether or not the user can still view them)."""
        with self._db() as db:
            return [r['sigil'] for r in db.execute('select distinct sigil from notifications where user = ?', (user,))]

    def notification_page(self, user: str, sigils: list[str], unread_only: bool, page: int, per_page: int) -> dict:
        """Newest first, only for ``sigils``. Returns items, total, pages and the clamped page."""
        where = 'n.user = ? and n.sigil in (select value from json_each(?))' + (' and n.read = 0' if unread_only else '')
        params = (user, json.dumps(sigils))
        with self._db() as db:
            total = db.execute(f'select count(*) from notifications n where {where}', params).fetchone()[0]  # noqa: S608
            pages = max(1, -(-total // per_page))
            page = min(max(page, 1), pages)
            rows = db.execute(
                f'select n.*, i.title from notifications n join issues i on i.sigil = n.sigil and i.number = n.number '  # noqa: S608
                f'where {where} order by n.created desc, n.id desc limit ? offset ?',
                (*params, per_page, (page - 1) * per_page)).fetchall()
        return {'items': [_item(r) for r in rows], 'total': total, 'pages': pages, 'page': page}

    def unread_count(self, user: str, sigils: list[str]) -> int:
        with self._db() as db:
            return db.execute('select count(*) from notifications where user = ? and read = 0 '
                              'and sigil in (select value from json_each(?))',
                              (user, json.dumps(sigils))).fetchone()[0]

    def mark_read(self, user: str, ids: list[int] | None) -> None:
        """Mark the given notification ids of ``user`` read, or all of them when ``ids`` is None."""
        with self._db() as db:
            if ids is None:
                db.execute('update notifications set read = 1 where user = ? and read = 0', (user,))
            else:
                db.execute('update notifications set read = 1 where user = ? and read = 0 '
                           'and id in (select value from json_each(?))', (user, json.dumps(ids)))
