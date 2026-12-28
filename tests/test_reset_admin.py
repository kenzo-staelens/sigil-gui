"""--reset-admin: new admin password, sessions and tokens end, non-admins are refused. Run with:  python3 -B -m unittest discover -s tests"""

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui import cli  # noqa: E402
from sigil_ui.auth.passwords import hash_password, verify_password  # noqa: E402
from sigil_ui.auth.store import AuthStore  # noqa: E402
from sigil_ui.config import Settings  # noqa: E402


class ResetAdminTest(unittest.TestCase):
    def test_reset_admin(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data = Path(tmp.name)
        store = AuthStore(data / '.auth.sqlite')
        store.add_user('root', hash_password('correct horse'), 'admin')
        store.add_user('bob', hash_password('correct horse'), 'user')
        session = store.create_session('root', 3600)
        token = store.add_token('root', 'cli', None)['token']

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.reset_admin(Settings.from_args(['--data', str(data), '--accounts', '--reset-admin', 'root']))
        self.assertEqual(code, 0)
        password = out.getvalue().split(': ', 1)[1].strip()
        self.assertTrue(verify_password(password, store.password_hash('root')[1]))
        self.assertFalse(verify_password('correct horse', store.password_hash('root')[1]))
        self.assertIsNone(store.session_user(session))
        self.assertIsNone(store.token_user(token))

        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = cli.reset_admin(Settings.from_args(['--data', str(data), '--accounts', '--reset-admin', 'bob']))
        self.assertEqual(code, 1)
        self.assertIn('not an admin', err.getvalue())


if __name__ == '__main__':
    unittest.main()
