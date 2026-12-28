"""Per-account storage that is not about sharing: session list, access tokens, preferences, summary counts.

Mixed into AuthStore, which provides ``_db()``.
"""

import hashlib
import json
import secrets
import sqlite3
import time
from datetime import datetime, timezone

from sigil_ui.errors import conflict, not_found

TOUCH_INTERVAL = 60  # seconds: last_seen / last_used are refreshed at most this often
MAX_TOKENS = 20
TOKEN_PREFIX = 'sgl_'


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def session_ref(token: str) -> str:
    """Opaque public id of a session: a slice of the stored hash, useless for signing in."""
    return digest(token)[:16]


def iso(timestamp: float | None) -> str | None:
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat(timespec='seconds') if timestamp else None


class AccountStoreMixin:
    @staticmethod
    def _touch(db: sqlite3.Connection, table: str, key_column: str, key: str, column: str) -> None:
        now = time.time()
        db.execute(f'update {table} set {column} = ? where {key_column} = ? '  # noqa: S608 (identifiers are constants)
                   f'and ({column} is null or {column} < ?)', (now, key, now - TOUCH_INTERVAL))

    # -- sessions ----------------------------------------------------------
    @staticmethod
    def _revoke_sessions(db: sqlite3.Connection, user: str, keep: str | None = None) -> int:
        return db.execute('delete from sessions where user = ? and substr(token_hash, 1, 16) != ?',
                          (user, keep or '')).rowcount

    def sessions(self, user: str, current: str | None) -> list[dict]:
        """Live sessions of ``user``, newest first. ``current`` is the caller's session ref."""
        with self._db() as db:
            rows = db.execute('select substr(token_hash, 1, 16) as ref, created, last_seen, user_agent from sessions '
                              'where user = ? and expires > ? order by coalesce(created, 0) desc',
                              (user, time.time())).fetchall()
        return [{'id': r['ref'], 'created': iso(r['created']), 'last_seen': iso(r['last_seen']),
                 'user_agent': r['user_agent'], 'current': r['ref'] == current} for r in rows]

    def revoke_session(self, user: str, ref: str) -> None:
        with self._db() as db:
            if not db.execute('delete from sessions where user = ? and substr(token_hash, 1, 16) = ?', (user, ref)).rowcount:
                raise not_found('session')

    def revoke_other_sessions(self, user: str, current: str) -> int:
        with self._db() as db:
            return self._revoke_sessions(db, user, current)

    # -- access tokens -----------------------------------------------------
    def tokens(self, user: str) -> list[dict]:
        with self._db() as db:
            rows = db.execute('select id, name, prefix, created, last_used, expires from tokens '
                              'where user = ? order by created desc', (user,)).fetchall()
        return [self._token_view(r) for r in rows]

    @staticmethod
    def _token_view(row: sqlite3.Row) -> dict:
        return {'id': row['id'], 'name': row['name'], 'prefix': row['prefix'], 'created': iso(row['created']),
                'last_used': iso(row['last_used']), 'expires_at': iso(row['expires'])}

    def add_token(self, user: str, name: str, expires_days: int | None) -> dict:
        """Returns the token's description plus the secret under ``token`` (shown once, only its hash is stored)."""
        secret = TOKEN_PREFIX + secrets.token_urlsafe(32)
        now = time.time()
        row = {'id': secrets.token_hex(8), 'name': name, 'prefix': secret[:8], 'created': now, 'last_used': None,
               'expires': now + expires_days * 86400 if expires_days else None}
        with self._db() as db:
            if db.execute('select count(*) from tokens where user = ?', (user,)).fetchone()[0] >= MAX_TOKENS:
                raise conflict(f'at most {MAX_TOKENS} access tokens per account: delete one first')
            db.execute('insert into tokens (id, user, name, prefix, hash, created, expires) values (?, ?, ?, ?, ?, ?, ?)',
                       (row['id'], user, name, row['prefix'], digest(secret), now, row['expires']))
        return {**self._token_view(row), 'token': secret}

    def delete_token(self, user: str, token_id: str) -> None:
        with self._db() as db:
            if not db.execute('delete from tokens where user = ? and id = ?', (user, token_id)).rowcount:
                raise not_found('token')

    def token_user(self, secret: str):
        """The (name, role) of the active account that owns a live token, else None."""
        with self._db() as db:
            row = db.execute('select u.name, u.role, t.id from tokens t join users u on u.name = t.user '
                             'where t.hash = ? and u.disabled = 0 and (t.expires is null or t.expires > ?)',
                             (digest(secret), time.time())).fetchone()
            if row:
                self._touch(db, 'tokens', 'id', row['id'], 'last_used')
        return (row['name'], row['role']) if row else None

    # -- preferences and summary ----------------------------------------------
    def preferences(self, user: str) -> dict:
        with self._db() as db:
            row = db.execute('select data from preferences where user = ?', (user,)).fetchone()
        try:
            stored = json.loads(row['data']) if row else {}
        except ValueError:
            return {}
        return stored if isinstance(stored, dict) else {}

    def save_preferences(self, user: str, values: dict) -> None:
        with self._db() as db:
            db.execute('insert or replace into preferences (user, data) values (?, ?)', (user, json.dumps(values)))

    def summary(self, user: str) -> dict:
        """Counts and creation time shown on the account page."""
        with self._db() as db:
            created = db.execute('select created from users where name = ?', (user,)).fetchone()
            counts = {
                'sessions': db.execute('select count(*) from sessions where user = ? and expires > ?',
                                       (user, time.time())).fetchone()[0],
                'tokens': db.execute('select count(*) from tokens where user = ?', (user,)).fetchone()[0],
                'sigils': db.execute('select count(*) from sigils where owner = ?', (user,)).fetchone()[0],
                'teams': db.execute('select count(*) from members where user = ?', (user,)).fetchone()[0],
            }
        return {'created_at': iso(created['created']) if created else None, **counts}

    def owned_sigils(self, user: str) -> list[str]:
        with self._db() as db:
            rows = db.execute('select name from sigils where owner = ? order by name', (user,)).fetchall()
        return [r['name'] for r in rows]
