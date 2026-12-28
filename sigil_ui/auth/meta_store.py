"""Sigil ownership and sharing records. Mixed into AuthStore, which provides ``_db()``.

Renaming or deleting a sigil moves or drops its issues, comments, labels, notifications and collection assignment
in the same transaction.
"""

import json
import sqlite3

from sigil_ui.errors import invalid, not_found

from .models import SigilMeta

SIGIL_TABLES = ('issues', 'issue_comments', 'issue_labels', 'notifications')  # keyed by sigil name, follow the sigil


class MetaStoreMixin:
    @staticmethod
    def _meta(row: sqlite3.Row, team_ids: frozenset[int]) -> SigilMeta:
        return SigilMeta(row['name'], row['owner'], row['visibility'], team_ids, bool(row['hidden']), row['link_token'],
                         row['owner_team'])

    def meta(self, name: str) -> SigilMeta | None:
        return self.metas([name]).get(name)

    def metas(self, names: list[str]) -> dict[str, SigilMeta]:
        """Records of the given sigils; names without a record are absent."""
        if not names:
            return {}
        names_json = json.dumps(names)
        with self._db() as db:
            rows = db.execute('select * from sigils where name in (select value from json_each(?))', (names_json,)).fetchall()
            shared: dict[str, set[int]] = {}
            for r in db.execute('select sigil, team_id from sigil_teams where sigil in (select value from json_each(?))',
                                (names_json,)):
                shared.setdefault(r['sigil'], set()).add(r['team_id'])
        return {r['name']: self._meta(r, frozenset(shared.get(r['name'], ()))) for r in rows}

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

    def move_owner(self, name: str, owner: str | None, owner_team: int | None) -> bool:
        """Set a sigil's owner in one transaction. A team takes it as private: legacy 'team' level becomes private and
        its team sharing goes. A user keeps the visibility. The collection goes when its owner is not the new one.
        Returns whether a collection was unassigned."""
        with self._db() as db:
            db.execute('begin immediate')  # the team check must hold the write lock, or a concurrent team delete slips in
            if owner_team is not None:
                if not db.execute('select 1 from teams where id = ?', (owner_team,)).fetchone():
                    raise not_found('team')  # checked here, not by the caller: a team deleted meanwhile must not be left as owner
                db.execute("update sigils set visibility = 'private' where name = ? and visibility = 'team'", (name,))
                db.execute('delete from sigil_teams where sigil = ?', (name,))
            db.execute('insert into sigils (name, owner, owner_team) values (?, ?, ?) '
                       'on conflict (name) do update set owner = excluded.owner, owner_team = excluded.owner_team',
                       (name, owner, owner_team))
            row = db.execute('select c.owner_user, c.owner_team from sigil_collection s '
                             'join collections c on c.id = s.collection_id where s.sigil = ?', (name,)).fetchone()
            if row is None:
                return False
            fits = row['owner_team'] == owner_team if owner_team is not None else row['owner_user'] == owner
            if fits:
                return False
            db.execute('delete from sigil_collection where sigil = ?', (name,))
            return True

    def rename_meta(self, old: str, new: str) -> None:
        with self._db() as db:
            db.execute('update sigils set name = ? where name = ?', (new, old))
            db.execute('update sigil_teams set sigil = ? where sigil = ?', (new, old))
            db.execute('delete from sigil_collection where sigil = ?', (new,))
            db.execute('update sigil_collection set sigil = ? where sigil = ?', (new, old))
            for table in SIGIL_TABLES:
                db.execute(f'update {table} set sigil = ? where sigil = ?', (new, old))  # noqa: S608 (constant names)
            db.execute('delete from issue_counters where sigil = ?', (new,))  # a leftover counter of an older sigil
            db.execute('update issue_counters set sigil = ? where sigil = ?', (new, old))

    def delete_meta(self, name: str) -> None:
        with self._db() as db:
            db.execute('delete from sigils where name = ?', (name,))
            db.execute('delete from sigil_teams where sigil = ?', (name,))
            db.execute('delete from sigil_collection where sigil = ?', (name,))
            for table in SIGIL_TABLES:
                db.execute(f'delete from {table} where sigil = ?', (name,))  # noqa: S608 (constant names)
            # issue_counters stays: a deleted sigil's issue numbers are never handed out again

    def sigil_for_link(self, token: str) -> str | None:
        with self._db() as db:
            row = db.execute('select name from sigils where link_token = ?', (token,)).fetchone()
        return row['name'] if row else None
