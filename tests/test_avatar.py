"""Profile pictures: PNG validation, storage, routes and their guards. Run with:  py -m unittest discover -s tests"""

import base64
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui.auth.access import AccessControl  # noqa: E402
from sigil_ui.auth.service import SESSION_COOKIE, AuthService  # noqa: E402
from sigil_ui.auth.store import AuthStore  # noqa: E402
from sigil_ui.errors import AppError  # noqa: E402
from sigil_ui.web.handlers.avatar_handlers import MAX_BYTES, AvatarHandlers  # noqa: E402
from sigil_ui.web.handlers.team_handlers import TeamHandlers  # noqa: E402
from sigil_ui.web.http import Request  # noqa: E402
from sigil_ui.web.router import Router  # noqa: E402


def png(width: int, height: int, pad: bytes = b'') -> bytes:
    """A PNG with a valid IHDR and IEND chunk; ``pad`` is appended after them."""
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body))
    header = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) + chunk(b'IEND', b'') + pad


def basic(user: str, secret: str) -> dict:
    return {'Authorization': 'Basic ' + base64.b64encode(f'{user}:{secret}'.encode()).decode()}


class AvatarTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = AuthStore(Path(tmp.name) / 'auth.sqlite')
        self.auth = AuthService(self.store)
        self.auth.create_user('alice', 'correct horse')
        self.auth.create_user('bob', 'correct horse')
        self.handlers = AvatarHandlers(self.auth)
        self.router = Router()
        self.router.add_all(self.handlers.routes())

    def signed_in(self, name: str):
        token = self.auth.login(name, 'correct horse', 'UA')
        return self.auth.identify('GET', {}, {SESSION_COOKIE: token}, {})

    def call(self, who, method: str, path: str, body: bytes = b''):
        handler, routed = self.router.resolve(Request(method, path, {}, body, principal=who))
        return handler(routed)

    def test_round_trip_serves_the_png_with_headers(self):
        data = png(64, 64)
        self.assertEqual(self.call(self.signed_in('alice'), 'PUT', '/api/account/avatar', data).status, 200)
        response = self.call(self.signed_in('bob'), 'GET', '/api/users/alice/avatar')
        self.assertEqual((response.status, response.body, response.content_type), (200, data, 'image/png'))
        self.assertEqual(response.headers['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(response.headers['Cache-Control'], 'private, max-age=60')

    def test_size_limits_are_inclusive(self):
        alice = self.signed_in('alice')
        for side in (16, 512):
            self.assertEqual(self.call(alice, 'PUT', '/api/account/avatar', png(side, side)).status, 200)
        for width, height in ((15, 64), (513, 64), (64, 0)):
            with self.assertRaises(AppError) as caught:
                self.call(alice, 'PUT', '/api/account/avatar', png(width, height))
            self.assertEqual(caught.exception.status, 422)

    def test_non_png_is_refused(self):
        alice = self.signed_in('alice')
        jpeg = b'\xff\xd8\xff\xe0' + b'\x00' * 40
        for body in (b'', b'\x89PNG', jpeg, b'GIF89a' + b'\x00' * 40):
            with self.assertRaises(AppError) as caught:
                self.call(alice, 'PUT', '/api/account/avatar', body)
            self.assertEqual(caught.exception.status, 422)

    def test_oversize_is_413(self):
        with self.assertRaises(AppError) as caught:
            self.call(self.signed_in('alice'), 'PUT', '/api/account/avatar', png(16, 16, pad=b'\x00' * MAX_BYTES))
        self.assertEqual(caught.exception.status, 413)

    def test_anonymous_get_and_put_are_401(self):
        anonymous = self.auth.identify('GET', {}, {}, {})
        for method, path in (('GET', '/api/users/alice/avatar'), ('PUT', '/api/account/avatar')):
            with self.assertRaises(AppError) as caught:
                self.call(anonymous, method, path, png(64, 64))
            self.assertEqual(caught.exception.status, 401)

    def test_token_and_basic_auth_are_refused_on_put_and_delete(self):
        basic_user = self.auth.identify('PUT', basic('alice', 'correct horse'), {}, {})
        self.assertIsNone(basic_user.session)
        for method, body in (('PUT', png(64, 64)), ('DELETE', b'')):
            with self.assertRaises(AppError) as caught:
                self.call(basic_user, method, '/api/account/avatar', body)
            self.assertEqual(caught.exception.status, 401)

    def test_missing_avatar_and_unknown_user_are_404_with_cache_header(self):
        bob = self.signed_in('bob')
        for name in ('bob', 'nobody'):
            response = self.call(bob, 'GET', f'/api/users/{name}/avatar')
            self.assertEqual(response.status, 404)
            self.assertEqual(response.headers['Cache-Control'], 'private, max-age=60')

    def test_delete_removes_the_picture(self):
        alice = self.signed_in('alice')
        self.call(alice, 'PUT', '/api/account/avatar', png(64, 64))
        self.assertEqual(self.call(alice, 'DELETE', '/api/account/avatar').status, 200)
        self.assertEqual(self.call(alice, 'GET', '/api/users/alice/avatar').status, 404)

    def test_delete_user_removes_the_picture(self):  # needs the glue: AuthStore.delete_user must drop the row
        self.call(self.signed_in('alice'), 'PUT', '/api/account/avatar', png(64, 64))
        self.store.delete_user('alice')
        self.assertIsNone(self.store.avatar('alice'))

    def test_accounts_off_is_404(self):
        handlers = AvatarHandlers(AuthService(None))
        with self.assertRaises(AppError) as caught:
            handlers.put(Request('PUT', '/api/account/avatar', {}, png(64, 64)))
        self.assertEqual(caught.exception.status, 404)

    def test_avatar_route_does_not_clash_with_user_search(self):
        team = TeamHandlers(self.auth, AccessControl(self.store))
        router = Router()
        router.add_all(team.routes())
        router.add_all(self.handlers.routes())
        search = router.resolve(Request('GET', '/api/users', {'q': 'al'}))
        self.assertEqual(search[0], team.users)
        found = router.resolve(Request('GET', '/api/users/alice/avatar', {}))
        self.assertEqual(found[1].params, {'name': 'alice'})


if __name__ == '__main__':
    unittest.main()
