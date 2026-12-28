"""Account settings: preferences, sessions, access tokens, export. Run with:  py -m unittest discover -s tests"""

import base64
import sys
import tempfile
import time
import unittest
import zipfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui.auth.access import AccessControl  # noqa: E402
from sigil_ui.auth.models import Principal, SigilMeta  # noqa: E402
from sigil_ui.auth.service import SESSION_COOKIE, AuthService  # noqa: E402
from sigil_ui.auth.store import AuthStore  # noqa: E402
from sigil_ui.errors import AppError  # noqa: E402
from sigil_ui.repository import Repository  # noqa: E402
from sigil_ui.store.fs_store import FsStore  # noqa: E402
from sigil_ui.web.guards import session_only  # noqa: E402
from sigil_ui.web.handlers.account_handlers import AccountHandlers  # noqa: E402
from sigil_ui.web.http import Request  # noqa: E402


def iso_ago(seconds: float) -> str:
    return datetime.fromtimestamp(time.time() - seconds, timezone.utc).isoformat(timespec='seconds')


def basic(user: str, secret: str) -> dict:
    return {'Authorization': 'Basic ' + base64.b64encode(f'{user}:{secret}'.encode()).decode()}


class AccountTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.store = AuthStore(self.dir / 'auth.sqlite')
        self.auth = AuthService(self.store)
        self.auth.create_user('alice', 'correct horse')
        self.auth.create_user('bob', 'correct horse')
        self.repo = Repository(FsStore(self.dir / 'sigils'))
        self.access = AccessControl(self.store)
        self.handlers = AccountHandlers(self.auth, self.repo)

    def identify(self, method='GET', headers=None, cookies=None):
        return self.auth.identify(method, headers or {}, cookies or {}, {})

    def request(self, who, method='GET', path='/', body=b'', **params):
        return Request(method, path, params.pop('query', {}), body, params, principal=who)

    def sign_in(self, name='alice', agent='UA'):
        token = self.auth.login(name, 'correct horse', agent)
        return token, self.identify(cookies={SESSION_COOKIE: token})

    # -- preferences ------------------------------------------------------------
    def test_preferences_defaults_partial_update_and_validation(self):
        self.assertEqual(self.auth.update_preferences('alice', {}),
                         {'theme': '', 'default_visibility': 'private', 'default_collection_id': '', 'show_arguments': False,
                          'rich_rows': True})
        self.auth.update_preferences('alice', {'theme': 'paper'})
        cid = self.store.add_collection('My group', None, 'alice', None)
        saved = self.auth.update_preferences('alice', {'default_collection_id': cid})
        self.assertEqual((saved['theme'], saved['default_collection_id']), ('paper', cid))
        for bad in ({'theme': 'neon'}, {'default_visibility': 'x'}, {'show_arguments': 1}, {'nope': 1},
                    {'default_collection_id': 'my group'}, {'default_collection_id': True},
                    {'default_collection_id': cid + 999}, {'theme': ['dark']}, [1]):
            with self.assertRaises(AppError, msg=bad) as caught:
                self.auth.update_preferences('alice', bad)
            self.assertEqual(caught.exception.status, 400)
        self.assertEqual(self.store.preferences('alice')['theme'], 'paper')  # failed updates change nothing

    def test_preferences_read_fills_defaults_and_saves_nothing(self):
        self.assertEqual(self.auth.preferences('bob')['default_visibility'], 'private')
        self.assertEqual(self.store.preferences('bob'), {})

    def test_describe_takes_a_prefetched_meta_and_usable_collection_hides_others(self):
        alice = Principal('alice', 'user')
        self.store.save_meta(SigilMeta('pub', 'bob', 'public'))
        self.assertEqual(self.access.describe(alice, 'pub', self.store.meta('pub')), self.access.describe(alice, 'pub'))
        cid = self.store.add_collection('Bobs', None, 'bob', None)
        self.assertEqual(self.access.usable_collection(Principal('bob', 'user'), cid)['id'], cid)
        with self.assertRaises(AppError) as caught:
            self.access.usable_collection(alice, cid)
        self.assertEqual(caught.exception.status, 404)

    # -- sessions ---------------------------------------------------------------------
    def test_sessions_list_revoke_and_password_change(self):
        first, who1 = self.sign_in(agent='A' * 300)
        second, who2 = self.sign_in(agent='B')
        listed = self.store.sessions('alice', who2.session)
        self.assertEqual([s['current'] for s in listed].count(True), 1)
        self.assertEqual(len(listed), 2)
        self.assertEqual(max(len(s['user_agent']) for s in listed), 120)
        self.assertNotIn(first, str(listed))  # ids are not the secret
        with self.assertRaises(AppError):
            self.store.revoke_session('bob', who1.session)  # not yours
        self.auth.change_own_password('alice', 'correct horse', 'another password', keep_session=who2.session)
        self.assertIsNone(self.store.session_user(first))
        self.assertIsNotNone(self.store.session_user(second))
        self.assertEqual(self.store.revoke_other_sessions('alice', who2.session), 0)

    def test_last_seen_is_refreshed_at_most_once_a_minute(self):
        token, who = self.sign_in()
        with self.store._db() as db:
            db.execute('update sessions set last_seen = ?', (time.time() - 3600,))
        self.store.session_user(token)
        stale = self.store.sessions('alice', None)[0]['last_seen']
        self.assertGreater(stale, iso_ago(120))  # refreshed (it was an hour old)
        with self.store._db() as db:
            db.execute('update sessions set last_seen = ?', (time.time() - 10,))
        self.store.session_user(token)
        self.assertLess(self.store.sessions('alice', None)[0]['last_seen'], iso_ago(5))  # within a minute: left alone

    def test_migrates_old_database(self):
        import sqlite3
        old = self.dir / 'old.sqlite'
        db = sqlite3.connect(old)
        db.executescript('create table users (name text primary key, password text not null, role text not null default '
                         "'user', disabled integer not null default 0); create table sessions (token_hash text primary key, "
                         "user text not null, expires real not null); insert into users values ('x', 'h', 'user', 0);"
                         "insert into sessions values ('abcdefabcdefabcdef', 'x', 9e12);")
        db.commit()
        db.close()
        store = AuthStore(old)
        self.assertIsNone(store.summary('x')['created_at'])
        self.assertIsNone(store.sessions('x', None)[0]['created'])

    # -- tokens -------------------------------------------------------------------------
    def test_token_is_shown_once_and_stored_hashed(self):
        made = self.auth.create_token('alice', ' laptop ', 30)
        secret = made['token']
        self.assertTrue(secret.startswith('sgl_') and made['prefix'] == secret[:8] and made['name'] == 'laptop')
        self.assertNotIn('token', self.store.tokens('alice')[0])
        with self.store._db() as db:
            dump = ' '.join(str(tuple(r)) for r in db.execute('select * from tokens'))
        self.assertNotIn(secret, dump)

    def test_token_only_works_for_safe_methods_as_basic_password(self):
        secret = self.auth.create_token('alice', 'ci')['token']
        self.assertEqual(self.identify('GET', basic('whatever', secret)).name, 'alice')
        self.assertEqual(self.identify('HEAD', basic('alice', secret)).name, 'alice')
        for method in ('POST', 'PUT', 'DELETE'):
            with self.assertRaises(AppError) as caught:
                self.identify(method, basic('alice', secret))
            self.assertEqual(caught.exception.status, 401)

    def test_token_is_not_enough_for_account_endpoints(self):
        secret = self.auth.create_token('alice', 'ci')['token']
        who = self.identify('GET', basic('alice', secret))
        for handler in (self.handlers.overview, self.handlers.tokens):
            with self.assertRaises(AppError) as caught:
                session_only(handler)(self.request(who))
            self.assertEqual(caught.exception.status, 401)
        _, session = self.sign_in()
        self.assertEqual(session_only(self.handlers.overview)(self.request(session)).status, 200)

    def test_expired_revoked_and_failed_tokens_are_rejected_and_throttled(self):
        secret = self.auth.create_token('alice', 'ci', 1)['token']
        with self.store._db() as db:
            db.execute('update tokens set expires = ?', (time.time() - 1,))
        with self.assertRaises(AppError):
            self.identify('GET', basic('alice', secret))
        live = self.auth.create_token('alice', 'live')
        self.store.delete_token('alice', live['id'])
        with self.assertRaises(AppError):
            self.identify('GET', basic('alice', live['token']))
        statuses = []
        for _ in range(12):
            try:
                self.identify('GET', basic('alice', 'sgl_wrong'))
            except AppError as e:
                statuses.append(e.status)
        self.assertEqual(statuses[-1], 429)

    def test_token_validation_and_limit(self):
        for name, days in (('', None), ('x' * 61, None), (5, None), ('ok', 0), ('ok', 366), ('ok', True), ('ok', 1.5)):
            with self.assertRaises(AppError, msg=(name, days)):
                self.auth.create_token('alice', name, days)
        for i in range(20):
            self.auth.create_token('alice', f't{i}')
        with self.assertRaises(AppError):
            self.auth.create_token('alice', 'one too many')
        self.auth.create_token('bob', 'separate budget')

    # -- export -------------------------------------------------------------------------
    def test_export_contains_only_own_sigils_in_folders(self):
        alice = Principal('alice', 'user')
        for name, owner in (('mine', 'alice'), ('theirs', 'bob')):
            self.repo.create(name)
            self.access.created(Principal(owner, 'user'), name)
        self.repo.create('orphan')  # no owner row
        self.store.save_meta(self.store.meta('mine'))
        response = self.handlers.export(self.request(alice))
        self.assertEqual(response.headers['Content-Disposition'], 'attachment; filename="alice-sigils.zip"')
        self.assertEqual(response.body, b'')
        self.addCleanup(response.file.close)
        names = zipfile.ZipFile(response.file).namelist()
        self.assertTrue(names and all(n.startswith('mine/') for n in names))


if __name__ == '__main__':
    unittest.main()
