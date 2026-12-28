"""Admin-issued password reset links. Run with:  python3 -B -m unittest tests.test_reset"""

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui.auth.access import AccessControl  # noqa: E402
from sigil_ui.auth.models import Principal  # noqa: E402
from sigil_ui.auth.passwords import hash_password  # noqa: E402
from sigil_ui.auth.service import AuthService  # noqa: E402
from sigil_ui.auth.store import AuthStore  # noqa: E402
from sigil_ui.errors import AppError  # noqa: E402
from sigil_ui.web.handlers.admin_handlers import AdminHandlers  # noqa: E402
from sigil_ui.web.handlers.auth_handlers import AuthHandlers  # noqa: E402
from sigil_ui.web.http import Request  # noqa: E402


class ResetTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.store = AuthStore(self.dir / 'auth.sqlite')
        self.auth = AuthService(self.store)
        self.auth.create_user('root', 'correct horse', 'admin')
        self.auth.create_user('alice', 'correct horse')
        self.auth.create_user('bob', 'correct horse')
        self.access = AccessControl(self.store)
        self.admin = AdminHandlers(self.auth, self.access)
        self.handlers = AuthHandlers(self.auth, self.access)
        self.root = Principal('root', 'admin')

    def request(self, who, body=b'', params=None):
        return Request('POST', '/', {}, body, params or {}, principal=who)

    def redeem_request(self, token, password='a new password'):
        return self.request(Principal(), json.dumps({'token': token, 'password': password}).encode())

    def issue(self, name='alice'):
        return self.auth.issue_reset('root', name)['token']

    def test_issue_then_redeem_once(self):
        token = self.issue()
        self.assertTrue(token.startswith('rst_'))
        response = self.handlers.reset_password(self.redeem_request(token))
        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(response.body), {'ok': True, 'user': 'alice'})
        self.assertNotIn('Set-Cookie', response.headers)  # does not sign in
        with self.assertRaises(AppError) as caught:
            self.handlers.reset_password(self.redeem_request(token))
        self.assertEqual((caught.exception.status, caught.exception.message), (422, 'invalid or expired reset link'))
        self.assertTrue(self.auth.login('alice', 'a new password'))

    def test_expired_link_is_refused(self):
        token = self.issue()
        with self.store._db() as db:
            db.execute('update reset_tokens set expires = ?', (time.time() - 1,))
        with self.assertRaises(AppError) as caught:
            self.auth.redeem_reset(token, 'a new password')
        self.assertEqual(caught.exception.status, 422)

    def test_reissue_replaces_the_earlier_link(self):
        first = self.issue()
        second = self.issue()
        self.assertNotEqual(first, second)
        with self.assertRaises(AppError):
            self.auth.redeem_reset(first, 'a new password')
        self.assertEqual(self.auth.redeem_reset(second, 'a new password'), 'alice')

    def test_redeem_ends_sessions_and_the_old_password_stops_working(self):
        session = self.auth.login('alice', 'correct horse')
        self.auth.redeem_reset(self.issue(), 'a new password')
        self.assertIsNone(self.store.session_user(session))
        with self.assertRaises(AppError) as caught:
            self.auth.login('alice', 'correct horse')
        self.assertEqual(caught.exception.status, 401)
        self.assertTrue(self.auth.login('alice', 'a new password'))

    def test_disabled_account_cannot_be_issued_or_redeemed(self):
        token = self.issue()
        self.store.update_user('alice', disabled=True)
        with self.assertRaises(AppError) as caught:
            self.auth.redeem_reset(token, 'a new password')
        self.assertEqual(caught.exception.status, 422)
        with self.assertRaises(AppError) as caught:
            self.auth.issue_reset('root', 'alice')
        self.assertEqual(caught.exception.status, 409)

    def test_unknown_user_is_404(self):
        with self.assertRaises(AppError) as caught:
            self.auth.issue_reset('root', 'nobody')
        self.assertEqual(caught.exception.status, 404)

    def test_admin_route_answers_201_with_the_link(self):
        response = self.admin.issue_reset(self.request(self.root, params={'name': 'alice'}))
        body = json.loads(response.body)
        self.assertEqual(response.status, 201)
        self.assertEqual(body['path'], f'/#/reset?token={body["token"]}')
        self.assertIn('expires_at', body)

    def test_only_admins_can_issue_links(self):
        with self.assertRaises(AppError) as caught:
            self.admin.issue_reset(self.request(Principal('bob', 'user'), params={'name': 'alice'}))
        self.assertEqual(caught.exception.status, 403)
        with self.assertRaises(AppError) as caught:
            self.admin.issue_reset(self.request(Principal(), params={'name': 'alice'}))
        self.assertEqual(caught.exception.status, 401)

    def test_weak_password_is_refused_and_the_link_survives(self):
        token = self.issue()
        with self.assertRaises(AppError) as caught:
            self.auth.redeem_reset(token, 'short')
        self.assertEqual(caught.exception.status, 422)
        self.assertEqual(self.auth.redeem_reset(token, 'long enough now'), 'alice')

    def test_admin_set_password_and_own_change_clear_the_link(self):
        alice_token = self.issue('alice')
        self.store.update_user('alice', password_hash=hash_password('admin chosen one'))
        with self.assertRaises(AppError):
            self.auth.redeem_reset(alice_token, 'a new password')
        bob_token = self.issue('bob')
        self.auth.change_own_password('bob', 'correct horse', 'another password')
        with self.assertRaises(AppError):
            self.auth.redeem_reset(bob_token, 'a new password')

    def test_only_the_hash_is_stored(self):
        token = self.issue()
        with self.store._db() as db:
            dump = ' '.join(str(tuple(r)) for r in db.execute('select * from reset_tokens'))
        self.assertNotIn(token, dump)
        self.assertNotIn(token[4:], dump)

    def test_deleting_the_account_clears_the_link(self):
        self.issue()
        self.store.delete_user('alice')
        with self.store._db() as db:
            self.assertEqual(db.execute("select count(*) from reset_tokens where user = 'alice'").fetchone()[0], 0)

    def test_accounts_off_is_422(self):
        handlers = AuthHandlers(AuthService(None), AccessControl(None))
        with self.assertRaises(AppError) as caught:
            handlers.reset_password(self.redeem_request('rst_x'))
        self.assertEqual(caught.exception.status, 422)


if __name__ == '__main__':
    unittest.main()
