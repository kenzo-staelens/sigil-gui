"""sqlite storage for accounts, sessions, teams and per-sigil sharing."""

import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from sigil_ui.errors import AppError, conflict, invalid, not_found

from .account_store import AccountStoreMixin, digest as _digest
from .collection_store import COLLECTION_SCHEMA, CollectionStoreMixin
from .issue_store import ISSUE_SCHEMA, IssueStoreMixin
from .models import ROLES, TEAM_ROLES, SigilMeta, User
from .notification_store import NOTIFICATION_SCHEMA, NotificationStoreMixin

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
"""

NEW_COLUMNS = (  # (table, column, type): added to databases that predate account settings
    ('users', 'created', 'real'),
    ('sessions', 'created', 'real'),
    ('sessions', 'last_seen', 'real'),
    ('sessions', 'user_agent', "text not null default ''"),
    ('issues', 'assignees', "text not null default '[]'"),
    ('sigils', 'owner_team', 'integer'),
)


MAX_USER_AGENT = 120


class TeamOwnsSigils(AppError):
    """409 for deleting a team that still owns sigils without a ``transfer_to`` user."""

    def __init__(self, sigils: int):
        super().__init__(409, f'team owns {sigils} sigils: hand them over with transfer_to')
        self.sigils = sigils


class AuthStore(AccountStoreMixin, CollectionStoreMixin, IssueStoreMixin, NotificationStoreMixin):
    def __init__(self, path: Path):
        self.path = path
        with self._db() as db:
            db.executescript(SCHEMA + COLLECTION_SCHEMA + ISSUE_SCHEMA + NOTIFICATION_SCHEMA)
            self._migrate(db)

    @staticmethod
    def _migrate(db: sqlite3.Connection) -> None:
        """Databases from before team roles / multi-team sharing / account settings."""
        for table, column, kind in NEW_COLUMNS:
            if column not in {r['name'] for r in db.execute(f'pragma table_info({table})')}:
                db.execute(f'alter table {table} add column {column} {kind}')  # noqa: S608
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
            db.execute('insert into users (name, password, role, created) values (?, ?, ?, ?)',
                       (name, password_hash, role, time.time()))

    def update_user(self, name: str, *, password_hash: str | None = None, role: str | None = None,
                    disabled: bool | None = None, keep_session: str | None = None) -> None:
        """A new password or a disabled account ends the user's sessions, except ``keep_session`` (a session ref)."""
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

    def delete_user(self, name: str) -> None:
        with self._db() as db:
            if db.execute("select 1 from members where user = ? and role = 'owner'", (name,)).fetchone():
                raise conflict(f'{name!r} owns a team: transfer or delete the team first')
            db.execute('delete from users where name = ?', (name,))
            db.execute('delete from sessions where user = ?', (name,))
            db.execute('delete from tokens where user = ?', (name,))
            db.execute('delete from preferences where user = ?', (name,))
            db.execute('delete from members where user = ?', (name,))
            db.execute('delete from notifications where user = ?', (name,))
            self._drop_owned_collections(db, 'owner_user', name)
            db.execute('update sigils set owner = null where owner = ?', (name,))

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

    # -- teams -------------------------------------------------------------
    def teams(self, user: str | None = None) -> list[dict]:
        """All teams, or only the ones ``user`` belongs to. Members come back as {name, role}."""
        with self._db() as db:
            teams = db.execute('select id, name from teams order by name').fetchall()
            members = db.execute('select team_id, user, role from members order by user').fetchall()
        result = [{'id': t['id'], 'name': t['name'],
                   'members': [{'name': m['user'], 'role': m['role']} for m in members if m['team_id'] == t['id']]}
                  for t in teams]
        return [t for t in result if user is None or any(m['name'] == user for m in t['members'])]

    def team(self, team_id: int) -> dict:
        found = next((t for t in self.teams() if t['id'] == team_id), None)
        if found is None:
            raise not_found('team')
        return found

    def team_ids_of(self, user: str) -> frozenset[int]:
        with self._db() as db:
            rows = db.execute('select team_id from members where user = ?', (user,)).fetchall()
        return frozenset(r['team_id'] for r in rows)

    def team_roles_of(self, user: str) -> dict[int, str]:
        """Team id -> the user's role in it (the keys are the teams the user belongs to)."""
        with self._db() as db:
            rows = db.execute('select team_id, role from members where user = ?', (user,)).fetchall()
        return {r['team_id']: r['role'] for r in rows}

    def add_team(self, name: str, owner: str) -> int:
        with self._db() as db:
            try:
                team_id = db.execute('insert into teams (name) values (?)', (name,)).lastrowid
            except sqlite3.IntegrityError as e:
                raise conflict(f'team {name!r} already exists') from e
            db.execute("insert into members values (?, ?, 'owner')", (team_id, owner))
            return team_id

    def rename_team(self, team_id: int, name: str) -> None:
        with self._db() as db:
            try:
                db.execute('update teams set name = ? where id = ?', (name, team_id))
            except sqlite3.IntegrityError as e:
                raise conflict(f'team {name!r} already exists') from e

    def set_member(self, team_id: int, user: str, role: str) -> None:
        """Add a member or change their role. Moving the owner role is ``transfer_team``."""
        if role not in TEAM_ROLES:
            raise invalid(f'role must be one of {", ".join(TEAM_ROLES)}')
        with self._db() as db:
            if not db.execute('select 1 from users where name = ?', (user,)).fetchone():
                raise not_found(f'user {user!r}')
            db.execute('insert or replace into members values (?, ?, ?)', (team_id, user, role))

    def remove_member(self, team_id: int, user: str) -> None:
        with self._db() as db:
            db.execute('delete from members where team_id = ? and user = ?', (team_id, user))

    def transfer_team(self, team_id: int, new_owner: str) -> None:
        """The previous owner stays on as team admin."""
        with self._db() as db:
            if not db.execute('select 1 from members where team_id = ? and user = ?', (team_id, new_owner)).fetchone():
                raise invalid(f'{new_owner!r} must be a member of the team first')
            db.execute("update members set role = 'admin' where team_id = ? and role = 'owner'", (team_id,))
            db.execute("update members set role = 'owner' where team_id = ? and user = ?", (team_id, new_owner))

    def delete_team(self, team_id: int, transfer_to: str | None = None) -> None:
        """Team-owned sigils block the delete (``TeamOwnsSigils``) unless ``transfer_to`` (an existing user) takes them."""
        with self._db() as db:
            owned = db.execute('select count(*) from sigils where owner_team = ?', (team_id,)).fetchone()[0]
            if transfer_to is not None:
                if not db.execute('select 1 from users where name = ?', (transfer_to,)).fetchone():
                    raise not_found(f'user {transfer_to!r}')
            if owned and transfer_to is None:
                raise TeamOwnsSigils(owned)
            if owned:  # sigils are never deleted: they become the recipient's, visibility unchanged
                db.execute('update sigils set owner = ?, owner_team = null where owner_team = ?', (transfer_to, team_id))
            db.execute('delete from teams where id = ?', (team_id,))
            db.execute('delete from members where team_id = ?', (team_id,))
            db.execute('delete from sigil_teams where team_id = ?', (team_id,))
            self._drop_owned_collections(db, 'owner_team', team_id)
            # sigils that were shared only with this team fall back to private
            db.execute("update sigils set visibility = 'private' where visibility = 'team' "
                       'and name not in (select sigil from sigil_teams)')

    # -- sigil sharing -----------------------------------------------------
    @staticmethod
    def _meta(row: sqlite3.Row, team_ids: frozenset[int]) -> SigilMeta:
        return SigilMeta(row['name'], row['owner'], row['visibility'], team_ids, bool(row['hidden']), row['link_token'],
                         row['owner_team'])

    def meta(self, name: str) -> SigilMeta | None:
        return self.all_meta().get(name)

    def all_meta(self) -> dict[str, SigilMeta]:
        with self._db() as db:
            rows = db.execute('select * from sigils').fetchall()
            shared: dict[str, set[int]] = {}
            for r in db.execute('select sigil, team_id from sigil_teams'):
                shared.setdefault(r['sigil'], set()).add(r['team_id'])
        return {r['name']: self._meta(r, frozenset(shared.get(r['name'], ()))) for r in rows}

    def save_meta(self, meta: SigilMeta) -> None:
        if meta.owner_team is not None and (meta.team_ids or meta.visibility not in ('private', 'public')):
            raise invalid('a team-owned sigil is private or public, with no team sharing')  # guard, the handlers check first
        with self._db() as db:
            db.execute('insert or replace into sigils (name, owner, visibility, hidden, link_token, owner_team) '
                       'values (?, ?, ?, ?, ?, ?)',
                       (meta.name, meta.owner, meta.visibility, int(meta.hidden), meta.link_token, meta.owner_team))
            db.execute('delete from sigil_teams where sigil = ?', (meta.name,))
            db.executemany('insert into sigil_teams values (?, ?)', [(meta.name, t) for t in meta.team_ids])

    def rename_meta(self, old: str, new: str) -> None:
        with self._db() as db:
            db.execute('update sigils set name = ? where name = ?', (new, old))
            db.execute('update sigil_teams set sigil = ? where sigil = ?', (new, old))
            db.execute('delete from sigil_collection where sigil = ?', (new,))
            db.execute('update sigil_collection set sigil = ? where sigil = ?', (new, old))
            for table in ('issues', 'issue_comments', 'issue_labels', 'notifications'):
                db.execute(f'update {table} set sigil = ? where sigil = ?', (new, old))  # noqa: S608 (constant names)
            db.execute('delete from issue_counters where sigil = ?', (new,))  # a leftover counter of an older sigil
            db.execute('update issue_counters set sigil = ? where sigil = ?', (new, old))

    def delete_meta(self, name: str) -> None:
        with self._db() as db:
            db.execute('delete from sigils where name = ?', (name,))
            db.execute('delete from sigil_teams where sigil = ?', (name,))
            db.execute('delete from sigil_collection where sigil = ?', (name,))
            for table in ('issues', 'issue_comments', 'issue_labels', 'notifications'):
                db.execute(f'delete from {table} where sigil = ?', (name,))  # noqa: S608 (constant names)
            # issue_counters stays: a deleted sigil's issue numbers are never handed out again

    def sigil_for_link(self, token: str) -> str | None:
        with self._db() as db:
            row = db.execute('select name from sigils where link_token = ?', (token,)).fetchone()
        return row['name'] if row else None
