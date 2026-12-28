"""Regression tests: reset ends tokens, junk tokens never hash, avatar and last-admin deletes are atomic, move_owner's team check.

Run with:  python3 -B -m unittest tests.test_review_fixes
"""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui.auth.access import AccessControl  # noqa: E402
from sigil_ui.auth.models import Principal, SigilMeta  # noqa: E402
from sigil_ui.auth.service import AuthService  # noqa: E402
from sigil_ui.auth.store import AuthStore  # noqa: E402
from sigil_ui.errors import AppError  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = AuthStore(Path(tmp.name) / 'auth.sqlite')
        self.auth = AuthService(self.store)
        self.auth.create_user('root', 'correct horse', 'admin')
        self.auth.create_user('alice', 'correct horse')


class ResetRevokesTokensTest(Base):
    def test_redeeming_a_reset_deletes_the_access_tokens(self):
        secret = self.auth.create_token('alice', 'ci')['token']
        self.assertEqual(self.store.token_user(secret), ('alice', 'user'))
        link = self.store.issue_reset('alice', 'root', 3600)[0]
        self.assertEqual(self.auth.redeem_reset(link, 'a new password'), 'alice')
        self.assertIsNone(self.store.token_user(secret))
        self.assertEqual(self.store.tokens('alice'), [])

    def test_invalid_token_is_refused_without_hashing(self):
        with mock.patch('sigil_ui.auth.service.hash_password') as hash_password:
            with self.assertRaises(AppError) as caught:
                self.auth.redeem_reset('rst_not-a-link', 'a new password')
        self.assertEqual((caught.exception.status, caught.exception.message), (422, 'invalid or expired reset link'))
        hash_password.assert_not_called()

    def test_a_spent_link_is_refused_again(self):
        link = self.store.issue_reset('alice', 'root', 3600)[0]
        self.auth.redeem_reset(link, 'a new password')
        with self.assertRaises(AppError) as caught:
            self.auth.redeem_reset(link, 'another password')
        self.assertEqual(caught.exception.status, 422)


class AtomicDeleteTest(Base):
    def test_avatar_row_goes_with_the_account_in_the_same_transaction(self):
        self.store.set_avatar('alice', b'png')
        with mock.patch.object(self.store, 'delete_avatar') as delete_avatar:
            self.store.delete_user('alice')
        delete_avatar.assert_not_called()
        with self.store._db() as db:
            self.assertEqual(db.execute("select count(*) from avatars where user = 'alice'").fetchone()[0], 0)

    def test_last_enabled_admin_is_refused_inside_the_store_and_nothing_is_deleted(self):
        with self.assertRaises(AppError) as caught:
            self.store.delete_user('root', keep_an_admin=True)
        self.assertEqual(caught.exception.status, 409)
        self.assertIsNotNone(self.store.user('root'))

    def test_admin_delete_path_does_not_apply_the_last_admin_rule(self):
        self.store.delete_user('root')
        self.assertIsNone(self.store.user('root'))

    def test_service_maps_the_store_refusal_to_409(self):
        with self.assertRaises(AppError) as caught:
            self.auth.delete_own_account('root', 'correct horse')
        self.assertEqual(caught.exception.status, 409)
        self.assertIsNotNone(self.store.user('root'))


class MoveOwnerTeamVanishesTest(Base):
    def test_team_deleted_before_the_write_is_404_and_no_owner_is_left(self):
        team = self.store.add_team('ops', 'alice')
        self.store.save_meta(SigilMeta('s', 'alice', 'private', frozenset(), False, None, None))
        self.store.delete_team(team)
        access = AccessControl(self.store)
        # the caller's early check saw the team before it vanished
        with mock.patch.object(self.store, 'team', return_value={'id': team, 'name': 'ops', 'members': []}):
            with self.assertRaises(AppError) as caught:
                access.move_owner(Principal('root', 'admin'), 's', {'owner_team': team})
        self.assertEqual(caught.exception.status, 404)
        self.assertIsNone(self.store.meta('s').owner_team)


if __name__ == '__main__':
    unittest.main()
