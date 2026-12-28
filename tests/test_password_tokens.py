"""A new password ends the account's access tokens, on self change and admin set alike. Run with:  python3 -B -m unittest tests.test_password_tokens"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui.auth.passwords import hash_password  # noqa: E402
from sigil_ui.auth.service import AuthService  # noqa: E402
from sigil_ui.auth.store import AuthStore  # noqa: E402


class PasswordTokensTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = AuthStore(Path(tmp.name) / 'auth.sqlite')
        self.auth = AuthService(self.store)
        self.auth.create_user('root', 'correct horse', 'admin')
        self.auth.create_user('alice', 'correct horse')

    def test_own_password_change_ends_tokens(self):
        secret = self.auth.create_token('alice', 'ci')['token']
        self.auth.change_own_password('alice', 'correct horse', 'another password')
        self.assertIsNone(self.store.token_user(secret))

    def test_admin_set_password_ends_tokens(self):
        secret = self.auth.create_token('alice', 'ci')['token']
        self.store.update_user('alice', password_hash=hash_password('admin chosen one'))
        self.assertIsNone(self.store.token_user(secret))


if __name__ == '__main__':
    unittest.main()
