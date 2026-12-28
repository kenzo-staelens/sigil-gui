"""Run with:  py -m unittest discover -s tests"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui.auth.access import AccessControl  # noqa: E402
from sigil_ui.auth.models import Principal, SigilMeta  # noqa: E402
from sigil_ui.auth.service import AuthService  # noqa: E402
from sigil_ui.auth.store import AuthStore  # noqa: E402
from sigil_ui.auth.teams import TeamService  # noqa: E402
from sigil_ui.errors import AppError  # noqa: E402


class SharingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = AuthStore(Path(tmp.name) / 'auth.sqlite')
        self.auth = AuthService(self.store)
        self.access = AccessControl(self.store)
        for name, role in (('root', 'admin'), ('alice', 'user'), ('bob', 'user'), ('carol', 'user')):
            self.auth.create_user(name, 'correct horse', role)
        self.team = self.store.add_team('ops', 'alice')
        self.store.set_member(self.team, 'bob', 'member')
        self.other_team = self.store.add_team('dev', 'alice')
        self.teams = TeamService(self.store)
        self.alice = self._who('alice')
        self.bob = self._who('bob')
        self.carol = self._who('carol')
        self.admin = self._who('root')
        self.guest = Principal()
        self.access.created(self.alice, 'tool')

    def _who(self, name):
        return Principal(name, 'admin' if name == 'root' else 'user', self.store.team_ids_of(name),
                         team_roles=self.store.team_roles_of(name))

    def allowed(self, who, check):
        try:
            getattr(self.access, check)(who, 'tool')
            return True
        except AppError:
            return False

    def test_private_is_owner_and_admin_only(self):
        self.assertTrue(self.allowed(self.alice, 'manageable'))
        self.assertTrue(self.allowed(self.admin, 'editable'))
        self.assertFalse(self.allowed(self.bob, 'viewable'))
        self.assertFalse(self.allowed(self.guest, 'viewable'))

    def test_team_members_edit_but_do_not_manage(self):
        self.access.set_sharing(self.alice, 'tool', {'visibility': 'team', 'team_id': self.team})
        self.assertTrue(self.allowed(self.bob, 'editable'))
        self.assertFalse(self.allowed(self.bob, 'manageable'))
        self.assertFalse(self.allowed(self.carol, 'viewable'))

    def test_public_is_read_only_for_others(self):
        self.assertFalse(self.allowed(self.carol, 'viewable'))
        self.access.set_sharing(self.alice, 'tool', {'visibility': 'public'})
        self.assertTrue(self.allowed(self.guest, 'viewable'))
        self.assertFalse(self.allowed(self.guest, 'editable'))

    def test_link_grants_view_but_is_never_listed(self):
        token = self.access.set_sharing(self.alice, 'tool', {'link': True})['link_token']
        holder = Principal(link_tokens=frozenset({token}))
        self.assertTrue(self.allowed(holder, 'viewable'))
        self.assertFalse(self.allowed(holder, 'editable'))
        self.assertEqual(self.access.listed(holder, ['tool']), [])
        self.access.set_sharing(self.alice, 'tool', {'link': False})
        self.assertFalse(self.allowed(holder, 'viewable'))

    def test_hidden_public_sigil_is_reachable_but_unlisted(self):
        self.access.set_sharing(self.alice, 'tool', {'visibility': 'public', 'hidden': True})
        self.assertTrue(self.allowed(self.guest, 'viewable'))
        self.assertEqual(self.access.listed(self.guest, ['tool']), [])
        self.assertEqual(self.access.listed(self.alice, ['tool']), ['tool'])
        self.assertEqual(self.access.listed(self.admin, ['tool']), ['tool'])

    def test_cannot_share_with_a_team_you_are_not_in(self):
        with self.assertRaises(AppError):
            self.access.set_sharing(self.alice, 'tool', {'visibility': 'team', 'team_id': 999})

    def test_new_sigil_is_private_and_shared_with_one_team_of_yours(self):
        self.assertEqual(self.access.sharing(self.alice, 'tool')['visibility'], 'private')
        self.access.set_sharing(self.alice, 'tool', {'visibility': 'team', 'team_id': self.team})
        self.assertTrue(self.allowed(self._who('bob'), 'editable'))
        self.assertEqual(self.access.sharing(self.alice, 'tool')['team_id'], self.team)
        self.assertNotIn(self.other_team, [t['id'] for t in self.access.sharing(self.admin, 'tool')['teams']])  # admins: own teams only
        self.store.delete_team(self.team)
        self.assertEqual(self.access.sharing(self.alice, 'tool')['visibility'], 'private')

    def test_team_admins_manage_members_but_only_the_owner_manages_admins(self):
        self.teams.add_member(self.alice, self.team, 'carol', 'admin')  # owner may appoint an admin
        carol = self._who('carol')
        self.teams.add_member(carol, self.team, 'root')  # admins add members
        with self.assertRaises(AppError):
            self.teams.add_member(carol, self.team, 'bob', 'admin')  # ...but not admins
        with self.assertRaises(AppError):
            self.teams.remove_member(self._who('bob'), self.team, 'root')  # plain members manage nothing
        self.teams.remove_member(carol, self.team, 'bob')
        with self.assertRaises(AppError):
            self.teams.remove_member(carol, self.team, 'alice')  # the owner stays

    def test_ownership_transfer_and_user_deletion(self):
        with self.assertRaises(AppError):
            self.store.delete_user('alice')  # still owns teams
        self.teams.transfer(self.alice, self.team, 'bob')
        roles = {m['name']: m['role'] for m in self.store.team(self.team)['members']}
        self.assertEqual(roles, {'alice': 'admin', 'bob': 'owner'})

    def test_deleting_a_user_unassigns_them_from_issues(self):
        number = self.store.add_issue('tool', 'alice', 'bug', '', [], ['bob', 'carol'])
        self.store.delete_user('bob')
        self.assertEqual(self.store.issue('tool', number)['assignees'], ['carol'])

    def test_keyed_lookups(self):
        self.store.save_meta(SigilMeta('tool', 'alice'))
        self.assertEqual(set(self.store.metas(['tool', 'nope'])), {'tool'})
        self.assertEqual(self.store.team_names([self.team, 999]), {self.team: 'ops'})
        self.assertEqual(self.store.team_roles(self.team), {'alice': 'owner', 'bob': 'member'})
        self.assertEqual(self.store.user('bob').name, 'bob')
        self.assertIsNone(self.store.user('nobody'))

    def test_registration_can_be_closed(self):
        self.auth.register('dave', 'correct horse')
        self.auth.registration = False
        with self.assertRaises(AppError):
            self.auth.register('erin', 'correct horse')

    def test_wrong_password_and_throttling(self):
        with self.assertRaises(AppError):
            self.auth.login('alice', 'nope')
        self.assertTrue(self.auth.login('alice', 'correct horse'))
        for _ in range(10):
            with self.assertRaises(AppError):
                self.auth.login('bob', 'nope')
        with self.assertRaises(AppError) as blocked:
            self.auth.login('bob', 'correct horse')
        self.assertEqual(blocked.exception.status, 429)


if __name__ == '__main__':
    unittest.main()
