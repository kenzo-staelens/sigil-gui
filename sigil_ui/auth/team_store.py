"""Teams and their members. Mixed into AuthStore, which provides ``_db()`` and ``_drop_owned_collections``.

Deleting a team moves or drops what it owns (sigils, collections) in the same transaction.
"""

import json
import sqlite3

from sigil_ui.errors import AppError, conflict, invalid, not_found

from .models import TEAM_ROLES


class TeamOwnsSigils(AppError):
    """409 for deleting a team that still owns sigils without a ``transfer_to`` user."""

    def __init__(self, sigils: int):
        super().__init__(409, f'team owns {sigils} sigils: hand them over with transfer_to')
        self.sigils = sigils


class TeamStoreMixin:
    def teams(self, user: str | None = None) -> list[dict]:
        """All teams, or only the ones ``user`` belongs to. Members come back as {name, role}."""
        with self._db() as db:
            teams = db.execute('select id, name from teams order by name').fetchall()
            members = db.execute('select team_id, user, role from members order by user').fetchall()
        by_team: dict[int, list[dict]] = {}
        for m in members:
            by_team.setdefault(m['team_id'], []).append({'name': m['user'], 'role': m['role']})
        result = [{'id': t['id'], 'name': t['name'], 'members': by_team.get(t['id'], [])} for t in teams]
        return [t for t in result if user is None or any(m['name'] == user for m in t['members'])]

    def team(self, team_id: int) -> dict:
        with self._db() as db:
            row = db.execute('select id, name from teams where id = ?', (team_id,)).fetchone()
            if row is None:
                raise not_found('team')
            members = db.execute('select user, role from members where team_id = ? order by user', (team_id,)).fetchall()
        return {'id': row['id'], 'name': row['name'], 'members': [{'name': m['user'], 'role': m['role']} for m in members]}

    def team_roles(self, team_id: int) -> dict[str, str]:
        """Member name -> team role."""
        with self._db() as db:
            rows = db.execute('select user, role from members where team_id = ?', (team_id,)).fetchall()
        return {r['user']: r['role'] for r in rows}

    def team_names(self, ids: list[int]) -> dict[int, str]:
        """Team id -> name, for the ids that exist."""
        with self._db() as db:
            rows = db.execute('select id, name from teams where id in (select value from json_each(?))',
                              (json.dumps(ids),)).fetchall()
        return {r['id']: r['name'] for r in rows}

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
            db.execute('begin immediate')  # the reads below must see the writes of a concurrent owner move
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
