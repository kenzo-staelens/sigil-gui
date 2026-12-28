"""Admin-issued password reset links: one live link per account, stored hashed, redeemed once.

Mixed into AuthStore, which provides ``_db()`` and ``_revoke_sessions``. ``RESET_SCHEMA`` joins the store's schema.
"""

import secrets
import sqlite3
import time

from .account_store import digest

RESET_SCHEMA = """
create table if not exists reset_tokens (user text primary key, hash text not null unique, expires real not null,
  created real not null, issued_by text not null);
"""
RESET_PREFIX = 'rst_'


class ResetStoreMixin:
    @staticmethod
    def clear_reset(db: sqlite3.Connection, user: str) -> None:
        """Forget the account's pending link: a password change or a deletion makes it pointless."""
        db.execute('delete from reset_tokens where user = ?', (user,))

    def issue_reset(self, user: str, issued_by: str, ttl: int) -> tuple[str, float]:
        """A new link secret for ``user``, replacing any earlier one. Returns (secret, expires); only its hash is stored."""
        secret = RESET_PREFIX + secrets.token_urlsafe(32)
        now = time.time()
        with self._db() as db:
            db.execute('insert or replace into reset_tokens (user, hash, expires, created, issued_by) values (?, ?, ?, ?, ?)',
                       (user, digest(secret), now + ttl, now, issued_by))
        return secret, now + ttl

    def peek_reset(self, secret: str) -> str | None:
        """The account a working link belongs to, without spending it; None if it is unknown, expired or disabled."""
        with self._db() as db:
            row = db.execute('select r.user from reset_tokens r join users u on u.name = r.user '
                             'where r.hash = ? and r.expires > ? and u.disabled = 0',
                             (digest(secret), time.time())).fetchone()
        return row['user'] if row else None

    def redeem_reset(self, secret: str, password_hash: str) -> str | None:
        """Sets the password, ends the sessions and deletes the access tokens of the account the link belongs to, in one transaction.

        Returns the username, or None for an unknown, expired, used or disabled link. Only a working link is spent.
        """
        with self._db() as db:
            rows = db.execute('delete from reset_tokens where hash = ? and expires > ? '
                              'and user in (select name from users where disabled = 0) returning user',
                              (digest(secret), time.time())).fetchall()
            if not rows:
                return None
            user = rows[0]['user']
            db.execute('update users set password = ? where name = ?', (password_hash, user))
            self._revoke_sessions(db, user)
            db.execute('delete from tokens where user = ?', (user,))  # a reset is the recovery from a leaked password: tokens go too
        return user
