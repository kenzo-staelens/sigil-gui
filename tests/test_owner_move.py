"""PUT /api/sigils/{name}/owner: hand a sigil to a team or to a user; storage, collection rule and the error answers.

Run with:  python3 -B -m unittest discover -s tests -p test_owner_move.py
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui.auth.access import AccessControl  # noqa: E402
from sigil_ui.auth.models import Principal, SigilMeta  # noqa: E402
from sigil_ui.auth.service import AuthService  # noqa: E402
from sigil_ui.auth.store import AuthStore  # noqa: E402
from sigil_ui.errors import AppError  # noqa: E402
from sigil_ui.repository import Repository  # noqa: E402
from sigil_ui.store.fs_store import FsStore  # noqa: E402
from sigil_ui.web.handlers.sigil_handlers import SigilHandlers  # noqa: E402
from sigil_ui.web.http import Request  # noqa: E402

PASSWORD = 'correct horse'


class Base(unittest.TestCase):
    """Team 'ops': olga owner, bob admin, vic viewer, carol and erin members. Team 'dev': frank owner, carol member.
    Team 'solo': frank owner only. dave outsider, boss site admin in no team."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.store = AuthStore(self.data / '.auth.sqlite')
        self.auth = AuthService(self.store)
        for name in ('olga', 'bob', 'vic', 'carol', 'erin', 'dave', 'frank'):
            self.auth.create_user(name, PASSWORD)
        self.auth.create_user('boss', PASSWORD, 'admin')
        self.ops = self.store.add_team('ops', 'olga')
        self.store.set_member(self.ops, 'bob', 'admin')
        self.store.set_member(self.ops, 'vic', 'viewer')
        self.store.set_member(self.ops, 'carol', 'member')
        self.store.set_member(self.ops, 'erin', 'member')
        self.dev = self.store.add_team('dev', 'frank')
        self.store.set_member(self.dev, 'carol', 'member')
        self.solo = self.store.add_team('solo', 'frank')
        self.repo = Repository(FsStore(self.data))
        self.access = AccessControl(self.store)
        self.sig = SigilHandlers(self.repo, self.access)

    def who(self, name: str | None) -> Principal:
        if name is None:
            return Principal()
        role = next(u.role for u in self.store.users() if u.name == name)
        roles = self.store.team_roles_of(name)
        return Principal(name, role, frozenset(roles), team_roles=roles)

    def move(self, who: str, name: str, body) -> tuple[int, object]:
        data = json.dumps(body).encode() if body is not None else b''
        request = Request('PUT', '/', {}, data, {'name': name}, principal=self.who(who))
        try:
            response = self.sig.move_owner(request)
        except AppError as e:
            return e.status, {'error': e.message}
        return response.status, json.loads(response.body)

    def create(self, who: str, name: str, **body) -> None:
        request = Request('POST', '/', {}, json.dumps({'name': name, **body}).encode(), {}, principal=self.who(who))
        self.assertEqual(self.sig.create(request).status, 201)


class MoveOwnerTest(Base):
    def setUp(self):
        super().setUp()
        self.create('carol', 'ops1', owner_team=self.ops)  # team-owned, created by carol
        self.create('carol', 'p1')  # personal, private
        self.create('carol', 'p2')
        self.store.save_meta(SigilMeta('leg', 'carol', 'team', frozenset({self.dev}), False, None, None))  # legacy level

    # -- the new owner -------------------------------------------------------------------------------------------
    def test_personal_to_team_keeps_the_creator_and_the_visibility(self):
        self.store.save_meta(SigilMeta('p2', 'carol', 'public', frozenset(), False, None, None))
        status, data = self.move('carol', 'p2', {'owner_team': self.ops})
        self.assertEqual(status, 200, data)
        self.assertEqual(data, {'owner': {'type': 'team', 'id': self.ops, 'name': 'ops'}, 'created_by': 'carol',
                                'collection_cleared': False})
        meta = self.store.meta('p2')
        self.assertEqual((meta.owner, meta.owner_team, meta.visibility), ('carol', self.ops, 'public'))

    def test_team_to_team(self):
        status, data = self.move('carol', 'ops1', {'owner_team': self.dev})
        self.assertEqual((status, data['owner']['name'], data['created_by']), (200, 'dev', 'carol'))
        self.assertEqual(self.access.sharing(self.who('carol'), 'ops1')['owner']['name'], 'dev')
        self.assertEqual(self.store.meta('ops1').owner_team, self.dev)
        self.assertTrue(self.repo.store.exists('ops1'))  # sigils are never deleted

    def test_team_to_user(self):
        status, data = self.move('carol', 'ops1', {'owner': 'erin'})
        self.assertEqual(status, 200, data)
        self.assertEqual((data['owner'], data['created_by']), ({'type': 'user', 'id': 'erin', 'name': 'erin'}, 'erin'))
        self.assertEqual((self.store.meta('ops1').owner, self.store.meta('ops1').owner_team), ('erin', None))

    def test_user_to_user(self):
        status, data = self.move('carol', 'p1', {'owner': 'erin'})
        self.assertEqual((status, data['owner']['id']), (200, 'erin'))
        self.assertEqual(self.store.meta('p1').owner, 'erin')

    def test_legacy_team_level_becomes_private_when_given_to_a_team(self):
        status, _ = self.move('carol', 'leg', {'owner_team': self.ops})
        self.assertEqual(status, 200)
        meta = self.store.meta('leg')
        self.assertEqual((meta.visibility, meta.team_ids, meta.owner_team), ('private', frozenset(), self.ops))

    def test_legacy_team_level_is_kept_when_given_to_a_user(self):
        self.assertEqual(self.move('carol', 'leg', {'owner': 'erin'})[0], 200)
        meta = self.store.meta('leg')
        self.assertEqual((meta.visibility, meta.owner, meta.owner_team), ('team', 'erin', None))

    def test_a_sigil_with_no_row_gets_one(self):
        self.repo.create('bare')  # on disk, no sharing record yet
        self.assertIsNone(self.store.meta('bare'))
        self.assertEqual(self.move('boss', 'bare', {'owner_team': self.ops})[0], 200)  # unmanaged: only an admin reaches it
        self.assertEqual(self.store.meta('bare').owner_team, self.ops)

    # -- collections ---------------------------------------------------------------------------------------------
    def test_collection_is_cleared_when_its_owner_is_not_the_new_owner(self):
        box = self.store.add_collection('Ops box', None, None, self.ops)
        self.store.set_sigil_collection('ops1', box)
        mine = self.store.add_collection('Mine', None, 'carol', None)
        self.store.set_sigil_collection('p1', mine)
        status, data = self.move('carol', 'ops1', {'owner_team': self.dev})
        self.assertEqual((status, data['collection_cleared']), (200, True))
        self.assertNotIn('ops1', self.store.collection_of_sigils())
        self.assertEqual(self.move('carol', 'p1', {'owner_team': self.ops})[1]['collection_cleared'], True)
        self.assertNotIn('p1', self.store.collection_of_sigils())

    def test_collection_is_kept_when_its_owner_matches_the_new_owner(self):
        box = self.store.add_collection('Ops box', None, None, self.ops)
        self.store.set_sigil_collection('p1', box)  # a personal sigil may sit in a team collection its creator can use
        status, data = self.move('carol', 'p1', {'owner_team': self.ops})
        self.assertEqual((status, data['collection_cleared']), (200, False))
        self.assertEqual(self.store.collection_of_sigils()['p1'], box)

    # -- what is kept --------------------------------------------------------------------------------------------
    def test_issues_link_and_hidden_survive_the_move(self):
        self.store.save_meta(SigilMeta('ops1', 'carol', 'private', frozenset(), True, 'tok', self.ops))
        self.store.add_issue('ops1', 'carol', 'Broken', 'body', [], [])
        self.assertEqual(self.move('carol', 'ops1', {'owner': 'erin'})[0], 200)
        meta = self.store.meta('ops1')
        self.assertEqual((meta.link_token, meta.hidden), ('tok', True))
        self.assertEqual(self.store.issue_counts(['ops1']), {'ops1': 1})

    # -- who may move it -----------------------------------------------------------------------------------------
    def test_a_member_who_did_not_create_it_cannot_move_it(self):
        self.assertEqual(self.move('erin', 'ops1', {'owner': 'erin'})[0], 403)
        self.assertEqual(self.store.meta('ops1').owner_team, self.ops)

    def test_unviewable_sigil_is_404(self):
        self.assertEqual(self.move('dave', 'ops1', {'owner': 'dave'})[0], 404)
        self.assertEqual(self.move('dave', 'p1', {'owner_team': self.solo})[0], 404)

    def test_target_team_needs_a_member_who_is_not_a_viewer(self):
        self.assertEqual(self.move('carol', 'p1', {'owner_team': self.solo})[0], 403)  # not a member
        self.create('vic', 'vp')
        self.assertEqual(self.move('vic', 'vp', {'owner_team': self.ops})[0], 403)  # viewer of ops
        self.assertEqual(self.store.meta('vp').owner_team, None)

    def test_site_admin_outside_the_team_may_hand_over(self):
        self.assertEqual(self.move('boss', 'ops1', {'owner_team': self.dev})[0], 200)
        self.assertEqual(self.move('boss', 'p1', {'owner_team': self.solo})[0], 200)

    def test_unknown_team_is_404(self):
        self.assertEqual(self.move('carol', 'p1', {'owner_team': 9999})[0], 404)

    def test_target_user_must_exist_and_be_enabled(self):
        self.assertEqual(self.move('carol', 'p1', {'owner': 'nobody'})[0], 404)
        self.store.update_user('erin', disabled=True)
        self.assertEqual(self.move('carol', 'p1', {'owner': 'erin'})[0], 404)

    # -- bad requests --------------------------------------------------------------------------------------------
    def test_exactly_one_key(self):
        self.assertEqual(self.move('carol', 'p1', {})[0], 422)
        self.assertEqual(self.move('carol', 'p1', {'owner': 'erin', 'owner_team': self.ops})[0], 422)
        self.assertEqual(self.move('carol', 'p1', None)[0], 422)

    def test_value_types(self):
        self.assertEqual(self.move('carol', 'p1', {'owner_team': 'ops'})[0], 422)
        self.assertEqual(self.move('carol', 'p1', {'owner_team': True})[0], 422)
        self.assertEqual(self.move('carol', 'p1', {'owner': 5})[0], 422)

    def test_no_op_is_422(self):
        self.assertEqual(self.move('carol', 'ops1', {'owner_team': self.ops})[0], 422)
        self.assertEqual(self.move('carol', 'p1', {'owner': 'carol'})[0], 422)
        self.assertEqual(self.store.meta('p1').owner, 'carol')


if __name__ == '__main__':
    unittest.main()
