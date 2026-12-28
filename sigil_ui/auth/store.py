"""sqlite storage for accounts, sessions, teams and per-sigil sharing. AuthStore composes the per-area mixins."""

import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from sigil_ui.errors import conflict, invalid, not_found

from .account_store import AccountStoreMixin, digest as _digest
from .avatar_store import AVATAR_SCHEMA, AvatarStoreMixin
from .collection_store import COLLECTION_SCHEMA, CollectionStoreMixin
from .issue_store import ISSUE_SCHEMA, IssueStoreMixin, _unassign
from .meta_store import MetaStoreMixin
from .models import ROLES, User
from .notification_store import NOTIFICATION_SCHEMA, NotificationStoreMixin
from .reset_store import RESET_SCHEMA, ResetStoreMixin
from .team_store import TeamOwnsSigils, TeamStoreMixin  # noqa: F401 (TeamOwnsSigils is imported from this module)

SCHEMA = """
create table if not exists users (name text primary key, password text not null,
  role text not null default 'user', disabled integer not null default 0);
create table if not exists sessions (token_hash text primary key, user text not null, expires real not null);
create table if not exists teams (id integer primary key autoincrement, name text not null unique);
create table if not exists members (team_id integer not null, user text not null,
  role text not null default 'member', primary key (team_id, user));
create table if not exists sigils (name text primary key, owner text, visibility text not null default 'private',
  team_id integer, hidden integer not null default 0, link_token text);  -- team_id: legacy, see sigil_teams
create table if not exists sigil_teams (sigil text not null, team_id integer not null, primary key (sigil, team_id));
create table if not exists tokens (id text primary key, user text not null, name text not null, prefix text not null,
  hash text not null unique, created real not null, last_used real, expires real);
create table if not exists preferences (user text primary key, data text not null);
create table if not exists retired_names (name text primary key, at real not null);
"""

NEW_COLUMNS = (  # (table, column, type): added to databases that predate account settings
    ('users', 'created', 'real'),
    ('sessions', 'created', 'real'),
    ('sessions', 'last_seen', 'real'),
    ('sessions', 'user_agent', "text not null default ''"),
    ('issues', 'assignees', "text not null default '[]'"),
    ('issue_comments', 'kind', "text not null default 'comment'"),
    ('issues', 'resolution', "text not null default ''"),
    ('issue_comments', 'resolution', "text not null default ''"),
    ('sigils', 'owner_team', 'integer'),
)


MAX_USER_AGENT = 120


class AuthStore(AccountStoreMixin, AvatarStoreMixin, CollectionStoreMixin, IssueStoreMixin, NotificationStoreMixin,
                ResetStoreMixin, TeamStoreMixin, MetaStoreMixin):
    def __init__(self, path: Path):
        self.path = path
        with self._db() as db:
            db.executescript(SCHEMA + AVATAR_SCHEMA + COLLECTION_SCHEMA + ISSUE_SCHEMA + NOTIFICATION_SCHEMA + RESET_SCHEMA)
            self._migrate(db)

    @staticmethod
    def _migrate(db: sqlite3.Connection) -> None:
        """Databases from before team roles / multi-team sharing / account settings."""
        for table, column, kind in NEW_COLUMNS:
            if column not in {r['name'] for r in db.execute(f'pragma table_info({table})')}:
                db.execute(f'alter table {table} add column {column} {kind}')  # noqa: S608
        db.execute("update issues set state = 'closed', resolution = 'resolved' where state = 'resolved'")  # unreleased state
        db.execute("update issue_comments set kind = 'closed', resolution = 'resolved' where kind = 'resolved'")
        if 'role' not in {r['name'] for r in db.execute('pragma table_info(members)')}:
            db.execute("alter table members add column role text not null default 'member'")
            db.execute('update members set role = \'owner\' where rowid in '
                       '(select min(rowid) from members group by team_id)')
        db.execute('insert or ignore into sigil_teams select name, team_id from sigils where team_id is not null')
        db.execute('update sigils set team_id = null where team_id is not null')
        db.execute("update sigils set visibility = 'public' where visibility = 'internal'")  # levels are now private < team < public
        db.execute('delete from sigil_teams where rowid not in (select min(rowid) from sigil_teams group by sigil)')

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:  # commit or roll back
                yield db
        finally:
            db.close()

    # -- users -------------------------------------------------------------
    def user_count(self) -> int:
        with self._db() as db:
            return db.execute('select count(*) from users').fetchone()[0]

    def users(self) -> list[User]:
        with self._db() as db:
            rows = db.execute('select name, role, disabled from users order by name').fetchall()
        return [User(r['name'], r['role'], bool(r['disabled'])) for r in rows]

    def user(self, name: str) -> User | None:
        with self._db() as db:
            row = db.execute('select name, role, disabled from users where name = ?', (name,)).fetchone()
        return User(row['name'], row['role'], bool(row['disabled'])) if row else None

    def search_users(self, text: str, limit: int = 8) -> list[str]:
        """Usernames containing ``text`` (prefix matches first), for pickers; disabled accounts are left out."""
        escaped = text.strip().lower().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        with self._db() as db:
            rows = db.execute(
                "select name from users where disabled = 0 and lower(name) like ? escape '\\' "
                "order by lower(name) like ? escape '\\' desc, name limit ?",
                (f'%{escaped}%', f'{escaped}%', limit)).fetchall()
        return [r['name'] for r in rows]

    def password_hash(self, name: str) -> tuple[User, str] | None:
        with self._db() as db:
            row = db.execute('select * from users where name = ?', (name,)).fetchone()
        return (User(row['name'], row['role'], bool(row['disabled'])), row['password']) if row else None

    def add_user(self, name: str, password_hash: str, role: str) -> None:
        if role not in ROLES:
            raise invalid(f'role must be one of {", ".join(ROLES)}')
        with self._db() as db:
            if db.execute('select 1 from users where name = ?', (name,)).fetchone():
                raise conflict(f'user {name!r} already exists')
            if db.execute('select 1 from retired_names where name = ?', (name,)).fetchone():
                raise conflict('that username was used by a deleted account')
            db.execute('insert into users (name, password, role, created) values (?, ?, ?, ?)',
                       (name, password_hash, role, time.time()))

    def update_user(self, name: str, *, password_hash: str | None = None, role: str | None = None,
                    disabled: bool | None = None, keep_session: str | None = None) -> None:
        """A new password or a disabled account ends the user's sessions, except ``keep_session`` (a session ref).
        A new password also deletes the account's access tokens.

        Role, password and disabled change in one transaction.
        """
        if role is not None and role not in ROLES:
            raise invalid(f'role must be one of {", ".join(ROLES)}')
        changes = {'password': password_hash, 'role': role, 'disabled': None if disabled is None else int(disabled)}
        changes = {k: v for k, v in changes.items() if v is not None}
        with self._db() as db:
            if not db.execute('select 1 from users where name = ?', (name,)).fetchone():
                raise not_found(f'user {name!r}')
            if changes:
                sets = ', '.join(f'{column} = ?' for column in changes)
                db.execute(f'update users set {sets} where name = ?', (*changes.values(), name))  # noqa: S608
            if password_hash is not None or disabled:
                self._revoke_sessions(db, name, keep_session)
            if password_hash is not None:
                self.clear_reset(db, name)
                db.execute('delete from tokens where user = ?', (name,))  # as in redeem_reset: a new password ends the tokens too

    def delete_user(self, name: str, *, keep_an_admin: bool = False) -> None:
        """Deletes the account in one transaction. ``keep_an_admin``: refuse (409) if it is the last enabled administrator.

        The check runs after the delete, so concurrent deletions of two admins serialize on the write lock and one of them fails.
        """
        with self._db() as db:
            if db.execute("select 1 from members where user = ? and role = 'owner'", (name,)).fetchone():
                raise conflict(f'{name!r} owns a team: transfer or delete the team first')
            was_admin = db.execute("select 1 from users where name = ? and role = 'admin' and disabled = 0", (name,)).fetchone()
            db.execute('delete from users where name = ?', (name,))
            if keep_an_admin and was_admin and not db.execute(
                    "select 1 from users where role = 'admin' and disabled = 0").fetchone():
                raise conflict('you are the last administrator: make another account an administrator first')  # rolls back
            db.execute('delete from sessions where user = ?', (name,))
            db.execute('delete from tokens where user = ?', (name,))
            db.execute('delete from preferences where user = ?', (name,))
            db.execute('delete from members where user = ?', (name,))
            db.execute('delete from notifications where user = ?', (name,))
            _unassign(db, name)
            self._drop_owned_collections(db, 'owner_user', name)
            db.execute('update sigils set owner = null where owner = ?', (name,))
            db.execute('insert or replace into retired_names (name, at) values (?, ?)', (name, time.time()))
            self.clear_reset(db, name)
            db.execute('delete from avatars where user = ?', (name,))

    # -- sessions ----------------------------------------------------------
    def create_session(self, user: str, ttl_seconds: int, user_agent: str = '') -> str:
        token = secrets.token_urlsafe(32)
        now = time.time()
        with self._db() as db:
            db.execute('delete from sessions where expires < ?', (now,))
            db.execute('insert into sessions (token_hash, user, expires, created, last_seen, user_agent) values (?, ?, ?, ?, ?, ?)',
                       (_digest(token), user, now + ttl_seconds, now, now, user_agent[:MAX_USER_AGENT]))
        return token

    def session_user(self, token: str) -> User | None:
        with self._db() as db:
            row = db.execute(
                'select u.name, u.role, u.disabled from sessions s join users u on u.name = s.user '
                'where s.token_hash = ? and s.expires > ?', (_digest(token), time.time())).fetchone()
            if row:
                self._touch(db, 'sessions', 'token_hash', _digest(token), 'last_seen')
        return User(row['name'], row['role'], bool(row['disabled'])) if row and not row['disabled'] else None

    def delete_session(self, token: str) -> None:
        with self._db() as db:
            db.execute('delete from sessions where token_hash = ?', (_digest(token),))
