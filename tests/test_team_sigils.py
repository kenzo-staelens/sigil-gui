"""Team-owned sigils: owner_team storage and migration, policy matrix, create/share/scope/fork/import, team deletion, accounts off.

Run with:  python3 -B -m unittest discover -s tests
"""

import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui.auth import policy  # noqa: E402
from sigil_ui.auth.access import AccessControl  # noqa: E402
from sigil_ui.auth.models import LOCAL, Principal, SigilMeta  # noqa: E402
from sigil_ui.auth.service import AuthService  # noqa: E402
from sigil_ui.auth.store import AuthStore  # noqa: E402
from sigil_ui.errors import AppError  # noqa: E402
from sigil_ui.repository import Repository  # noqa: E402
from sigil_ui.store.fs_store import FsStore  # noqa: E402
from sigil_ui.web.handlers.collection_handlers import CollectionHandlers  # noqa: E402
from sigil_ui.web.handlers.sigil_handlers import SigilHandlers  # noqa: E402
from sigil_ui.web.handlers.team_handlers import TeamHandlers  # noqa: E402
from sigil_ui.web.http import Request  # noqa: E402

PASSWORD = 'correct horse'


class Base(unittest.TestCase):
    """Team 'ops' (olga owner, bob admin, carol / erin / gina members), team 'dev' (frank owner, carol member).
    dave is an outsider, boss a site admin in no team. A sigil store on disk."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.store = AuthStore(self.data / '.auth.sqlite')
        self.auth = AuthService(self.store)
        for name in ('olga', 'bob', 'carol', 'erin', 'gina', 'dave', 'frank'):
            self.auth.create_user(name, PASSWORD)
        self.auth.create_user('boss', PASSWORD, 'admin')
        self.ops = self.store.add_team('ops', 'olga')
        self.store.set_member(self.ops, 'bob', 'admin')
        for name in ('carol', 'erin', 'gina'):
            self.store.set_member(self.ops, name, 'member')
        self.dev = self.store.add_team('dev', 'frank')
        self.store.set_member(self.dev, 'carol', 'member')
        self.repo = Repository(FsStore(self.data))
        self.access = AccessControl(self.store)
        self.sig = SigilHandlers(self.repo, self.access)
        self.coll = CollectionHandlers(self.repo, self.access)
        self.teams = TeamHandlers(self.auth, self.access)

    def who(self, name: str | None) -> Principal:
        if name is None:
            return Principal()
        role = next(u.role for u in self.store.users() if u.name == name)
        roles = self.store.team_roles_of(name)
        return Principal(name, role, frozenset(roles), team_roles=roles)

    def send(self, handler, who: Principal, body=None, query=None, **params) -> tuple[int, object]:
        data = json.dumps(body).encode() if body is not None else b''
        return self._call(handler, Request('POST', '/', query or {}, data, params, principal=who))

    def raw(self, handler, who: Principal, data: bytes, query=None) -> tuple[int, object]:
        return self._call(handler, Request('POST', '/', query or {}, data, {}, principal=who))

    @staticmethod
    def _call(handler, request: Request) -> tuple[int, object]:
        try:
            response = handler(request)
        except AppError as e:
            return e.status, {'error': e.message}
        return response.status, json.loads(response.body) if response.body else None

    def create(self, who: str, name: str, **body) -> tuple[int, object]:
        return self.send(self.sig.create, self.who(who), {'name': name, **body})

    def names(self, who: str, scope: str | None = None, team: int | None = None) -> list[str]:
        query = {}
        if scope:
            query['scope'] = scope
        if team is not None:
            query['team'] = str(team)
        status, data = self.send(self.sig.search, self.who(who), query=query)
        self.assertEqual(status, 200, data)
        return [s['name'] for s in data['items']]


# -- storage -----------------------------------------------------------------------------------------------------------
class OwnerTeamStoreTest(Base):
    def test_owner_team_round_trips_through_save_and_read(self):
        meta = SigilMeta('rt', 'carol', 'public', frozenset(), True, 'tok', self.ops)
        self.store.save_meta(meta)
        self.assertEqual(self.store.meta('rt'), meta)
        self.assertEqual(self.store.all_meta()['rt'].owner_team, self.ops)

    def test_rename_keeps_owner_team(self):
        self.store.save_meta(SigilMeta('rt', 'carol', 'private', frozenset(), False, None, self.ops))
        self.store.rename_meta('rt', 'rt2')
        self.assertEqual(self.store.meta('rt2').owner_team, self.ops)
        self.assertIsNone(self.store.meta('rt'))

    def test_team_owned_with_team_sharing_is_refused_by_the_store(self):
        with self.assertRaises(AppError) as caught:
            self.store.save_meta(SigilMeta('bad', 'carol', 'team', frozenset({self.dev}), False, None, self.ops))
        self.assertEqual(caught.exception.status, 422)

    def test_old_database_gets_the_column_and_keeps_legacy_levels(self):
        path = self.data / 'old.sqlite'
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript(
                "create table sigils (name text primary key, owner text, visibility text not null default 'private',"
                " team_id integer, hidden integer not null default 0, link_token text);"
                "insert into sigils values ('legacy', 'carol', 'team', 1, 0, null), ('old', 'bob', 'internal', null, 0, null);")
        old = AuthStore(path)
        with closing(sqlite3.connect(path)) as db:
            columns = {r[1] for r in db.execute('pragma table_info(sigils)')}
            left_over = db.execute('select team_id from sigils where team_id is not null').fetchall()
        self.assertIn('owner_team', columns)
        self.assertEqual(left_over, [])  # legacy team column moved into sigil_teams
        legacy = old.meta('legacy')
        self.assertEqual((legacy.visibility, legacy.team_ids, legacy.owner_team), ('team', frozenset({1}), None))
        self.assertEqual(old.meta('old').visibility, 'public')  # 'internal' became 'public'
        # opening it again is a no-op, and a migrated row takes an owner team like any other
        again = AuthStore(path)
        again.save_meta(SigilMeta('legacy', 'carol', 'private', frozenset(), False, None, 1))
        self.assertEqual(again.meta('legacy').owner_team, 1)


# -- policy ------------------------------------------------------------------------------------------------------------
# (who, view, edit, manage) on a private team-owned sigil made by carol (a member at the time)
MATRIX = [
    ('olga', True, True, True),  # team owner
    ('bob', True, True, True),  # team admin
    ('carol', True, True, True),  # creator, still a member
    ('erin', True, True, False),  # plain member, not the creator
    ('dave', False, False, False),  # outsider
    ('boss', True, True, True),  # site admin, in no team
    (None, False, False, False),  # anonymous
]


class PolicyMatrixTest(Base):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.create('carol', 'ops1', owner_team=self.ops)[0], 201)
        self.assertEqual(self.create('gina', 'ops2', owner_team=self.ops)[0], 201)
        self.store.remove_member(self.ops, 'gina')  # creator who has left the team

    def test_private_team_sigil_matrix(self):
        meta = self.store.meta('ops1')
        for name, view, edit, manage in MATRIX:
            with self.subTest(who=name):
                who = self.who(name)
                self.assertEqual((policy.can_view(who, meta), policy.can_edit(who, meta), policy.can_manage(who, meta)),
                                 (view, edit, manage))

    def test_creator_who_left_the_team_loses_all_rights(self):
        meta = self.store.meta('ops2')
        gina = self.who('gina')
        self.assertEqual((policy.can_view(gina, meta), policy.can_edit(gina, meta), policy.can_manage(gina, meta)),
                         (False, False, False))
        status, _ = self.send(self.sig.set_sharing, gina, {'visibility': 'public'}, name='ops2')
        self.assertEqual(status, 404)  # not viewable: looks like a missing sigil

    def test_public_team_sigil_is_read_only_for_everyone_else(self):
        self.store.save_meta(SigilMeta('ops1', 'carol', 'public', frozenset(), False, None, self.ops))
        for name in ('dave', None):
            with self.subTest(who=name):
                who = self.who(name)
                meta = self.store.meta('ops1')
                self.assertEqual((policy.can_view(who, meta), policy.can_edit(who, meta)), (True, False))

    def test_handlers_follow_the_matrix(self):
        self.assertEqual(self.send(self.sig.get, self.who('erin'), name='ops1')[0], 200)
        self.assertEqual(self.send(self.sig.get, self.who('dave'), name='ops1')[0], 404)
        self.assertEqual(self.send(self.sig.set_sharing, self.who('erin'), {'visibility': 'public'}, name='ops1')[0], 403)
        self.assertEqual(self.send(self.sig.set_sharing, self.who('carol'), {'visibility': 'public'}, name='ops1')[0], 200)


# -- create ------------------------------------------------------------------------------------------------------------
class CreateTest(Base):
    def test_member_creates_a_team_sigil_outsider_cannot(self):
        status, data = self.create('erin', 'erinteam', owner_team=self.ops)
        self.assertEqual(status, 201, data)
        self.assertEqual((data['access']['owner_team'], data['access']['owner'], data['access']['visibility']),
                         ({'id': self.ops, 'name': 'ops'}, 'erin', 'private'))
        self.assertEqual(self.create('dave', 'davesig', owner_team=self.ops)[0], 403)
        self.assertFalse(self.repo.store.exists('davesig'))

    def test_owner_resolution(self):
        status, data = self.create('carol', 'personal')
        self.assertEqual((status, data['access']['owner_team']), (201, None))  # no team: the user
        status, data = self.create('carol', 'viaex', owner_team=self.dev)
        self.assertEqual((status, data['access']['owner_team']['name']), (201, 'dev'))  # explicit team

    def test_collection_team_is_used_when_no_team_is_given(self):
        ops_box = self.coll.create(Request('POST', '/', {}, json.dumps({'name': 'Ops box', 'owner_team': self.ops}).encode(),
                                           {}, principal=self.who('bob'))).body
        collection_id = json.loads(ops_box)['id']
        status, data = self.create('carol', 'boxed', collection_id=collection_id)
        self.assertEqual((status, data['access']['owner_team']['id']), (201, self.ops))

    def test_explicit_team_must_match_the_collection_team(self):
        dev_box = self.store.add_collection('Dev box', None, None, self.dev)
        self.assertEqual(self.create('carol', 'clash', owner_team=self.ops, collection_id=dev_box)[0], 422)
        self.assertFalse(self.repo.store.exists('clash'))

    def test_team_sigil_in_a_personal_collection_is_refused(self):
        mine = self.store.add_collection('Mine', None, 'carol', None)
        self.assertEqual(self.create('carol', 'nope', owner_team=self.ops, collection_id=mine)[0], 422)
        self.assertFalse(self.repo.store.exists('nope'))

    def test_moving_a_team_sigil_to_a_personal_or_other_team_collection_is_refused(self):
        status, _ = self.create('carol', 'mover', owner_team=self.ops)
        self.assertEqual(status, 201)
        mine = self.store.add_collection('Mine', None, 'carol', None)
        dev_box = self.store.add_collection('Dev box', None, None, self.dev)
        self.assertEqual(self.send(self.coll.set_sigil_collection, self.who('carol'), {'collection_id': mine}, name='mover')[0], 422)
        self.assertEqual(self.send(self.coll.set_sigil_collection, self.who('carol'), {'collection_id': dev_box}, name='mover')[0], 422)
        self.assertNotIn('mover', self.store.collection_of_sigils())

    def test_accounts_off_ignores_owner_team(self):
        handlers = SigilHandlers(self.repo, AccessControl(None))
        status, data = self._call(handlers.create, Request('POST', '/', {}, json.dumps({'name': 'offteam', 'owner_team': 1}).encode(),
                                                          {}, principal=LOCAL))
        self.assertEqual((status, data['access']['owner_team']), (201, None))


# -- sharing -----------------------------------------------------------------------------------------------------------
class TeamSharingTest(Base):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.create('carol', 'ops1', owner_team=self.ops)[0], 201)

    def test_team_level_and_team_id_are_refused(self):
        carol = self.who('carol')
        for body in ({'visibility': 'team'}, {'visibility': 'team', 'team_id': self.ops}, {'visibility': 'private', 'team_id': self.dev}):
            with self.subTest(body=body):
                self.assertEqual(self.send(self.sig.set_sharing, carol, body, name='ops1')[0], 422)
        self.assertEqual(self.store.meta('ops1').visibility, 'private')

    def test_public_and_link_keep_the_owner_team(self):
        carol = self.who('carol')
        status, data = self.send(self.sig.set_sharing, carol, {'visibility': 'public', 'link': True}, name='ops1')
        self.assertEqual(status, 200, data)
        meta = self.store.meta('ops1')
        self.assertEqual((meta.visibility, meta.owner, meta.owner_team, meta.team_ids), ('public', 'carol', self.ops, frozenset()))
        self.assertTrue(meta.link_token)
        status, data = self.send(self.sig.get_sharing, carol, name='ops1')
        self.assertEqual((data['owner'], data['created_by']), ({'type': 'team', 'id': self.ops, 'name': 'ops'}, 'carol'))
        self.assertIsNone(data['team_id'])


# -- scopes and team filter --------------------------------------------------------------------------------------------
class ScopeTest(Base):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.create('bob', 'teamsig', owner_team=self.ops)[0], 201)  # bob is not the one checked below
        self.assertEqual(self.create('carol', 'carolmine')[0], 201)

    def test_member_sees_the_team_sigil_on_dashboard_and_shared_not_mine(self):
        self.assertIn('teamsig', self.names('carol', 'dashboard'))
        self.assertIn('teamsig', self.names('carol', 'shared'))
        self.assertNotIn('teamsig', self.names('carol', 'mine'))
        self.assertEqual(self.names('carol', 'mine'), ['carolmine'])

    def test_owner_sees_it_on_mine_only_when_personal(self):
        self.assertIn('teamsig', self.names('bob', 'dashboard'))
        self.assertNotIn('teamsig', self.names('bob', 'mine'))

    def test_outsider_sees_nothing_of_the_team(self):
        self.assertEqual(self.names('dave', 'dashboard'), [])
        self.assertEqual(self.names('dave', 'shared'), [])
        self.assertEqual(self.names('dave', team=self.ops), [])

    def test_team_filter_lists_only_team_sigils_for_members(self):
        self.assertEqual(self.names('carol', team=self.ops), ['teamsig'])
        self.assertEqual(self.names('carol', team=self.dev), [])
        self.assertEqual(self.names('boss', team=self.ops), [])  # a site admin outside the team is no member

    def test_team_sigil_is_private_on_the_team_page_with_team_label(self):
        status, data = self.send(self.sig.search, self.who('carol'), query={'team': str(self.ops)})
        item = data['items'][0]
        self.assertEqual((item['access']['visibility'], item['access']['owner_team']['name']), ('private', 'ops'))


# -- fork and import ---------------------------------------------------------------------------------------------------
class ForkImportTest(Base):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.create('carol', 'ops1', owner_team=self.ops)[0], 201)
        self.assertEqual(self.create('bob', 'pub', owner_team=self.ops)[0], 201)
        self.send(self.sig.set_sharing, self.who('bob'), {'visibility': 'public'}, name='pub')

    def test_fork_into_a_team_or_as_yourself(self):
        status, data = self.send(self.sig.fork, self.who('carol'), {'name': 'ops1fork', 'owner_team': self.ops}, name='ops1')
        self.assertEqual((status, data['access']['owner_team']['name']), (201, 'ops'))
        status, data = self.send(self.sig.fork, self.who('erin'), {'name': 'pubfork'}, name='pub')
        self.assertEqual((status, data['access']['owner'], data['access']['owner_team'], data['access']['visibility']),
                         (201, 'erin', None, 'private'))

    def test_fork_into_a_team_you_are_not_in_is_refused(self):
        status, _ = self.send(self.sig.fork, self.who('dave'), {'name': 'nofork', 'owner_team': self.ops}, name='pub')
        self.assertEqual(status, 403)
        self.assertFalse(self.repo.store.exists('nofork'))

    def test_import_into_a_team(self):
        archive = self.repo.export('ops1')
        self.repo.delete('ops1')
        self.access.removed('ops1')
        status, _ = self.raw(self.sig.import_archive, self.who('dave'), archive, {'owner_team': str(self.ops)})
        self.assertEqual(status, 403)
        status, data = self.raw(self.sig.import_archive, self.who('carol'), archive, {'owner_team': str(self.ops)})
        self.assertEqual((status, data['access']['owner_team']['id'], data['access']['owner']), (201, self.ops, 'carol'))

    def test_import_without_a_team_is_the_users(self):
        archive = self.repo.export('ops1')
        self.repo.delete('ops1')
        self.access.removed('ops1')
        status, data = self.raw(self.sig.import_archive, self.who('carol'), archive)
        self.assertEqual((status, data['access']['owner_team'], data['access']['owner']), (201, None, 'carol'))


# -- team deletion and departed users ----------------------------------------------------------------------------------
class TeamDeleteTest(Base):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.create('carol', 'ops1', owner_team=self.ops)[0], 201)
        self.assertEqual(self.create('bob', 'pub', owner_team=self.ops)[0], 201)
        self.send(self.sig.set_sharing, self.who('bob'), {'visibility': 'public'}, name='pub')

    def delete(self, who: str, transfer_to: str | None = None, team: int | None = None) -> tuple[int, object]:
        query = {'transfer_to': transfer_to} if transfer_to else {}
        return self.send(self.teams.delete, self.who(who), query=query, id=str(team or self.ops))

    def test_team_with_sigils_answers_409_with_the_count(self):
        self.assertEqual(self.delete('olga'), (409, {'error': 'team owns 2 sigils: hand them over with transfer_to', 'sigils': 2}))
        self.assertIsNotNone(self.store.team(self.ops))

    def test_only_the_owner_may_delete(self):
        self.assertEqual(self.delete('bob', 'dave')[0], 403)

    def test_unknown_transfer_target_is_404_and_changes_nothing(self):
        self.assertEqual(self.delete('olga', 'nobody')[0], 404)
        self.assertEqual(self.store.meta('ops1').owner_team, self.ops)

    def test_transfer_hands_sigils_to_the_user_and_keeps_visibility(self):
        self.assertEqual(self.delete('olga', 'dave')[0], 204)
        ops1, pub = self.store.meta('ops1'), self.store.meta('pub')
        self.assertEqual((ops1.owner, ops1.owner_team, ops1.visibility), ('dave', None, 'private'))
        self.assertEqual((pub.owner, pub.owner_team, pub.visibility), ('dave', None, 'public'))
        self.assertTrue(self.repo.store.exists('ops1'))  # never deleted
        self.assertNotIn('ops', [t['name'] for t in self.store.teams()])
        self.assertEqual(sorted(self.names('dave', 'mine')), ['ops1', 'pub'])

    def test_empty_team_deletes_without_transfer(self):
        empty = self.store.add_team('empty', 'olga')
        self.assertEqual(self.delete('olga', team=empty)[0], 204)
        self.assertEqual([t['name'] for t in self.store.teams()], ['dev', 'ops'])

    def test_deleting_a_user_keeps_the_team_and_nulls_the_owner(self):
        self.assertEqual(self.create('gina', 'ginasig', owner_team=self.ops)[0], 201)
        self.store.delete_user('gina')
        meta = self.store.meta('ginasig')
        self.assertEqual((meta.owner, meta.owner_team), (None, self.ops))
        self.assertEqual(self.send(self.sig.get, self.who('erin'), name='ginasig')[1]['access']['owner_team']['name'], 'ops')


if __name__ == '__main__':
    unittest.main()
