"""Deleting your own account. Run with:  python3 -B -m unittest tests.test_account_delete"""

import base64
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui.auth.access import AccessControl  # noqa: E402
from sigil_ui.auth.models import LOCAL, Principal  # noqa: E402
from sigil_ui.auth.service import SESSION_COOKIE, AuthService  # noqa: E402
from sigil_ui.auth.store import AuthStore  # noqa: E402
from sigil_ui.errors import AppError  # noqa: E402
from sigil_ui.repository import Repository  # noqa: E402
from sigil_ui.store.fs_store import FsStore  # noqa: E402
from sigil_ui.web.guards import session_only  # noqa: E402
from sigil_ui.web.handlers.account_handlers import AccountHandlers  # noqa: E402
from sigil_ui.web.http import Request  # noqa: E402


class DeleteAccountTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.store = AuthStore(self.dir / 'auth.sqlite')
        self.auth = AuthService(self.store)
        self.auth.create_user('root', 'correct horse', 'admin')
        self.auth.create_user('carol', 'correct horse')
        self.auth.create_user('bob', 'correct horse')
        self.repo = Repository(FsStore(self.dir / 'sigils'))
        self.access = AccessControl(self.store)
        self.handlers = AccountHandlers(self.auth, self.repo)

    def sign_in(self, name):
        token = self.auth.login(name, 'correct horse', 'UA')
        return token, self.auth.identify('DELETE', {}, {SESSION_COOKIE: token}, {})

    def delete(self, who, password='correct horse'):
        body = f'{{"password": "{password}"}}'.encode()
        return self.handlers.delete_account(Request('DELETE', '/api/account', {}, body, principal=who))

    def test_removes_sessions_tokens_preferences_and_memberships(self):
        team = self.store.add_team('ops', 'bob')
        self.store.set_member(team, 'carol', 'member')
        token, who = self.sign_in('carol')
        self.auth.create_token('carol', 'ci')
        self.auth.update_preferences('carol', {'theme': 'paper'})
        self.store.add_collection('mine', None, 'carol', None)
        self.assertEqual(self.delete(who).status, 200)
        self.assertIsNone(self.store.session_user(token))
        self.assertIsNone(self.store.user('carol'))
        self.assertEqual(self.store.tokens('carol'), [])
        self.assertEqual(self.store.preferences('carol'), {})
        self.assertEqual(self.store.team_ids_of('carol'), frozenset())
        self.assertEqual(self.store.owned_sigils('carol'), [])

    def test_personal_sigils_stay_unowned_and_team_sigils_stay_with_their_team(self):
        team = self.store.add_team('ops', 'bob')
        self.store.set_member(team, 'carol', 'member')
        self.repo.create('mine')
        self.access.created(Principal('carol', 'user'), 'mine')
        self.repo.create('shared')
        self.access.created(Principal('carol', 'user'), 'shared', owner_team=team)
        _, who = self.sign_in('carol')
        self.delete(who)
        self.assertTrue(self.repo.store.exists('mine') and self.repo.store.exists('shared'))
        self.assertIsNone(self.store.meta('mine').owner)
        self.assertEqual(self.store.meta('shared').owner_team, team)
        self.assertEqual(self.store.teams('bob')[0]['name'], 'ops')

    def test_wrong_password_is_401_and_repeated_guesses_are_throttled(self):
        _, who = self.sign_in('carol')
        for _ in range(10):
            with self.assertRaises(AppError) as caught:
                self.delete(who, 'wrong password')
            self.assertEqual(caught.exception.status, 401)
        with self.assertRaises(AppError) as caught:
            self.delete(who)  # even the right password is refused while throttled
        self.assertEqual(caught.exception.status, 429)
        self.assertIsNotNone(self.store.user('carol'))

    def test_team_owner_is_409_and_keeps_the_account(self):
        self.store.add_team('ops', 'carol')
        _, who = self.sign_in('carol')
        with self.assertRaises(AppError) as caught:
            self.delete(who)
        self.assertEqual(caught.exception.status, 409)
        self.assertIsNotNone(self.store.user('carol'))

    def test_last_enabled_admin_is_409_and_a_second_admin_lets_go(self):
        _, who = self.sign_in('root')
        with self.assertRaises(AppError) as caught:
            self.delete(who)
        self.assertEqual(caught.exception.status, 409)
        self.auth.create_user('root2', 'correct horse', 'admin')
        self.assertEqual(self.delete(who).status, 200)
        self.assertIsNone(self.store.user('root'))

    def test_retired_name_cannot_be_registered_again(self):
        _, who = self.sign_in('carol')
        self.delete(who)
        with self.assertRaises(AppError) as caught:
            self.auth.create_user('carol', 'correct horse')
        self.assertEqual(caught.exception.status, 409)
        self.assertEqual(caught.exception.message, 'that username was used by a deleted account')

    def test_response_clears_the_session_cookie(self):
        _, who = self.sign_in('carol')
        response = self.delete(who)
        self.assertIn(f'{SESSION_COOKIE}=;', response.headers['Set-Cookie'])
        self.assertIn('Max-Age=0', response.headers['Set-Cookie'])

    def test_only_a_session_cookie_may_delete_and_accounts_off_is_401(self):
        token = self.auth.create_token('carol', 'ci')['token']
        headers = {'Authorization': 'Basic ' + base64.b64encode(f'carol:{token}'.encode()).decode()}
        basic = self.auth.identify('GET', headers, {}, {})  # an access token is read only: it identifies on GET
        route = session_only(self.handlers.delete_account)
        for who in (basic, LOCAL):
            with self.assertRaises(AppError) as caught:
                route(Request('DELETE', '/api/account', {}, b'{}', principal=who))
            self.assertEqual(caught.exception.status, 401)


if __name__ == '__main__':
    unittest.main()
