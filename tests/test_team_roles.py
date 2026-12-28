"""Per-team read-only role ``viewer``: policy matrix, handlers, and who may hand out the roles.

Run with:  python3 -B -m unittest tests.test_team_roles
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui.auth import policy  # noqa: E402
from sigil_ui.auth.access import AccessControl  # noqa: E402
from sigil_ui.auth.models import Principal, SigilMeta  # noqa: E402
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
    """Team 'ops': olga owner, bob admin, vic viewer, carol member. Team 'dev': frank owner, carol and vic members.
    dave is an outsider, boss a site admin in no team, ana a plain account with no team."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.store = AuthStore(self.data / '.auth.sqlite')
        self.auth = AuthService(self.store)
        for name in ('olga', 'bob', 'vic', 'carol', 'dave', 'frank', 'ana'):
            self.auth.create_user(name, PASSWORD)
        self.auth.create_user('boss', PASSWORD, 'admin')
        self.ops = self.store.add_team('ops', 'olga')
        self.store.set_member(self.ops, 'bob', 'admin')
        self.store.set_member(self.ops, 'vic', 'viewer')
        self.store.set_member(self.ops, 'carol', 'member')
        self.dev = self.store.add_team('dev', 'frank')
        self.store.set_member(self.dev, 'carol', 'member')
        self.store.set_member(self.dev, 'vic', 'member')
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

    def names(self, who: str, team: int | None = None) -> list[str]:
        query = {'team': str(team)} if team is not None else {}
        status, data = self.send(self.sig.search, self.who(who), query=query)
        self.assertEqual(status, 200, data)
        return [s['name'] for s in data['items']]


# (who, view, edit, manage) on a private team-owned sigil made by carol (a member of ops)
MATRIX = [
    ('olga', True, True, True),  # team owner
    ('bob', True, True, True),  # team admin
    ('vic', True, False, False),  # viewer: reads, never writes
    ('carol', True, True, True),  # creator, still a member
    ('dave', False, False, False),  # outsider
    ('boss', True, True, True),  # site admin, in no team
    (None, False, False, False),  # anonymous
]


class PolicyTest(Base):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.create('carol', 'ops1', owner_team=self.ops)[0], 201)

    def test_private_team_sigil_matrix_with_viewer(self):
        meta = self.store.meta('ops1')
        for name, view, edit, manage in MATRIX:
            with self.subTest(who=name):
                who = self.who(name)
                self.assertEqual((policy.can_view(who, meta), policy.can_edit(who, meta), policy.can_manage(who, meta)),
                                 (view, edit, manage))

    def test_viewer_lists_the_sigil_and_a_link_only_viewer_does_not(self):
        self.store.save_meta(SigilMeta('ops1', 'carol', 'private', frozenset(), False, 'tok', self.ops))
        meta = self.store.meta('ops1')
        self.assertTrue(policy.is_listed(self.who('vic'), meta))
        link_only = Principal('dave', 'user', link_tokens=frozenset({'tok'}))
        self.assertTrue(policy.can_view(link_only, meta))
        self.assertFalse(policy.is_listed(link_only, meta))

    def test_site_admin_who_is_a_viewer_in_the_team_manages_nothing_there(self):
        self.store.set_member(self.ops, 'boss', 'viewer')
        meta = self.store.meta('ops1')
        boss = self.who('boss')
        self.assertEqual((policy.can_view(boss, meta), policy.can_edit(boss, meta), policy.can_manage(boss, meta)),
                         (True, False, False))
        self.assertEqual(self.create('frank', 'dev1', owner_team=self.dev)[0], 201)
        self.assertTrue(policy.can_manage(boss, self.store.meta('dev1')))  # not a viewer of dev: admin rights

    def test_public_team_sigil_is_read_only_for_a_viewer(self):
        self.store.save_meta(SigilMeta('ops1', 'carol', 'public', frozenset(), False, None, self.ops))
        meta = self.store.meta('ops1')
        vic = self.who('vic')
        self.assertEqual((policy.can_view(vic, meta), policy.can_edit(vic, meta)), (True, False))

    def test_legacy_team_level_sigil_is_read_only_for_a_viewer_of_its_team(self):
        self.store.save_meta(SigilMeta('leg', 'carol', 'team', frozenset({self.ops}), False, None, None))
        meta = self.store.meta('leg')
        vic, carol = self.who('vic'), self.who('carol')
        self.assertEqual((policy.can_view(vic, meta), policy.can_edit(vic, meta)), (True, False))
        self.assertEqual((policy.can_view(carol, meta), policy.can_edit(carol, meta)), (True, True))  # legacy members unchanged
        self.assertEqual(policy.can_view(self.who('dave'), meta), False)

    def test_viewer_cannot_use_a_team_collection_but_members_can(self):
        box = self.store.add_collection('Ops box', None, None, self.ops)
        meta = self.store.meta('ops1')
        status, data = self.send(self.coll.list, self.who('vic'))
        ops_box = next(c for c in data['items'] if c['id'] == box)
        self.assertEqual((ops_box['can_use'], ops_box['can_manage']), (False, False))
        self.assertTrue(policy.can_use_collection(self.who('carol'), ops_box['owner'],
                                                  self.store.team_roles(self.ops), meta))


class ViewerHandlersTest(Base):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.create('carol', 'ops1', owner_team=self.ops)[0], 201)
        self.box = self.store.add_collection('Ops box', None, None, self.ops)

    def test_viewer_cannot_create_into_the_team(self):
        status, data = self.create('vic', 'vx', owner_team=self.ops)
        self.assertEqual((status, data['error']), (403, 'you can only read in that team'))
        self.assertFalse(self.repo.store.exists('vx'))

    def test_viewer_cannot_create_into_a_team_collection(self):
        status, _ = self.send(self.sig.create, self.who('vic'), {'name': 'vy', 'collection_id': self.box})
        self.assertEqual(status, 403)
        self.assertFalse(self.repo.store.exists('vy'))

    def test_viewer_cannot_fork_into_the_team(self):
        status, data = self.send(self.sig.fork, self.who('vic'), {'name': 'vfork', 'owner_team': self.ops}, name='ops1')
        self.assertEqual((status, data['error']), (403, 'you can only read in that team'))
        self.assertFalse(self.repo.store.exists('vfork'))

    def test_viewer_cannot_import_into_the_team(self):
        status, _ = self.raw(self.sig.import_archive, self.who('vic'), b'', query={'owner_team': str(self.ops)})
        self.assertEqual(status, 403)

    def test_viewer_cannot_put_a_team_sigil_into_a_team_collection(self):
        status, _ = self.send(self.coll.set_sigil_collection, self.who('vic'), {'collection_id': self.box}, name='ops1')
        self.assertEqual(status, 403)
        self.assertNotIn('ops1', self.store.collection_of_sigils())

    def test_viewer_sees_team_collections_and_team_search(self):
        self.assertIn('ops1', self.names('vic', team=self.ops))
        status, data = self.send(self.coll.list, self.who('vic'))
        self.assertIn('Ops box', [c['name'] for c in data['items']])
        status, data = self.send(self.teams.detail, self.who('vic'), id=str(self.ops))
        self.assertEqual(status, 200, data)

    def test_viewer_cannot_edit_or_share_a_team_sigil(self):
        self.assertEqual(self.send(self.sig.save, self.who('vic'), {'view': {'name': 'ops1'}}, name='ops1')[0], 403)
        self.assertEqual(self.send(self.sig.set_sharing, self.who('vic'), {'visibility': 'public'}, name='ops1')[0], 403)

    def test_viewer_can_share_own_sigil_with_a_team_they_write_to_only(self):
        self.assertEqual(self.create('vic', 'mine')[0], 201)
        self.assertEqual(self.send(self.sig.set_sharing, self.who('vic'), {'visibility': 'team', 'team_id': self.ops},
                                   name='mine')[0], 422)
        self.assertEqual(self.send(self.sig.set_sharing, self.who('vic'), {'visibility': 'team', 'team_id': self.dev},
                                   name='mine')[0], 200)

    def test_sharing_picker_skips_teams_where_you_are_a_viewer(self):
        self.create('vic', 'mine')
        self.assertEqual(self.access.sharing(self.who('vic'), 'mine')['teams'], [{'id': self.dev, 'name': 'dev'}])


class RoleAssignmentTest(Base):
    def add(self, who: str, name: str, role: str) -> tuple[int, object]:
        return self.send(self.teams.add_member, self.who(who), {'name': name, 'role': role}, id=str(self.ops))

    def test_admin_adds_a_viewer(self):
        self.assertEqual(self.add('bob', 'ana', 'viewer')[0], 201)
        self.assertEqual(self.store.team_roles(self.ops)['ana'], 'viewer')

    def test_admin_cannot_add_an_admin(self):
        self.assertEqual(self.add('bob', 'ana', 'admin')[0], 403)
        self.assertNotIn('ana', self.store.team_roles(self.ops))

    def test_owner_adds_an_admin_and_admin_cannot_change_roles(self):
        self.assertEqual(self.add('olga', 'ana', 'member')[0], 201)
        self.assertEqual(self.send(self.teams.set_role, self.who('bob'), {'role': 'viewer'}, id=str(self.ops), user='ana')[0], 403)
        self.assertEqual(self.send(self.teams.set_role, self.who('olga'), {'role': 'admin'}, id=str(self.ops), user='ana')[0], 200)
        self.assertEqual(self.store.team_roles(self.ops)['ana'], 'admin')

    def test_viewer_cannot_manage_members(self):
        self.assertEqual(self.add('vic', 'ana', 'member')[0], 403)

    def test_owner_can_set_a_member_to_viewer(self):
        self.assertEqual(self.send(self.teams.set_role, self.who('olga'), {'role': 'viewer'}, id=str(self.ops), user='carol')[0], 200)
        self.assertEqual(self.store.team_roles(self.ops)['carol'], 'viewer')
