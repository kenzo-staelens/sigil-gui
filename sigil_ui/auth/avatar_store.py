"""Profile pictures: one PNG per account, in the ``avatars`` table of ``<data>/.auth.sqlite``. Validation is in the handler."""

import time

from sigil_ui.errors import not_found

AVATAR_SCHEMA = """
create table if not exists avatars (user text primary key, data blob not null, updated real not null);
"""


class AvatarStoreMixin:
    def set_avatar(self, user: str, data: bytes) -> None:
        with self._db() as db:
            db.execute('begin immediate')  # the check must see a concurrent delete_user; retired names are gone from users
            if not db.execute('select 1 from users where name = ?', (user,)).fetchone():
                raise not_found(f'user {user!r}')  # 404 via the server's AppError handling
            db.execute('insert into avatars (user, data, updated) values (?, ?, ?) '
                       'on conflict(user) do update set data = excluded.data, updated = excluded.updated',
                       (user, data, time.time()))

    def avatar(self, user: str) -> bytes | None:
        with self._db() as db:
            row = db.execute('select data from avatars where user = ?', (user,)).fetchone()
        return bytes(row['data']) if row else None

    def delete_avatar(self, user: str) -> None:
        with self._db() as db:
            db.execute('delete from avatars where user = ?', (user,))
