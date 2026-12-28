"""Profile pictures: PUT/DELETE /api/account/avatar (own picture) and GET /api/users/{name}/avatar. Session cookie only.

Only PNG, 16 to 512 px on each side, at most 256 KiB. With accounts off every route answers 404.
"""

import struct
from urllib.parse import unquote

from sigil_ui.auth.service import AuthService
from sigil_ui.auth.store import AuthStore
from sigil_ui.errors import invalid, too_large
from sigil_ui.web.guards import require_store, session_only
from sigil_ui.web.http import Request, Response, json_response
from sigil_ui.web.router import Handler

MAX_BYTES = 256 * 1024
MIN_SIDE, MAX_SIDE = 16, 512
PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'
CACHE_CONTROL = 'private, max-age=60'


def check_png(data: bytes) -> None:
    """413 over the size cap; 422 unless ``data`` is a PNG whose IHDR size is within bounds."""
    if len(data) > MAX_BYTES:
        raise too_large(f'picture is larger than {MAX_BYTES // 1024} KiB')
    # signature, then the IHDR chunk: length (4), type (4), width and height as big-endian uint32
    if len(data) < 24 or not data.startswith(PNG_SIGNATURE) or data[12:16] != b'IHDR':
        raise invalid('send a PNG picture')
    width, height = struct.unpack('>II', data[16:24])
    if not all(MIN_SIDE <= side <= MAX_SIDE for side in (width, height)):
        raise invalid(f'picture must be {MIN_SIDE} to {MAX_SIDE} pixels on each side')


class AvatarHandlers:
    def __init__(self, auth: AuthService):
        self.auth = auth

    @property
    def store(self) -> AuthStore:
        return require_store(self.auth, 'avatar')

    def _guard(self, handler: Handler) -> Handler:
        guarded = session_only(handler)

        def run(request: Request) -> Response:
            _ = self.store  # accounts off: 404 before the session check
            return guarded(request)
        return run

    def put(self, request: Request) -> Response:
        check_png(request.body)
        self.store.set_avatar(request.principal.name, request.body)
        return json_response({'ok': True})

    def delete(self, request: Request) -> Response:
        self.store.delete_avatar(request.principal.name)
        return json_response({'ok': True})

    def get(self, request: Request) -> Response:
        data = self.store.avatar(unquote(request.params['name']))
        response = Response(200, data, 'image/png') if data is not None else json_response({'error': 'avatar not found'}, 404)
        response.headers['Cache-Control'] = CACHE_CONTROL
        response.headers['X-Content-Type-Options'] = 'nosniff'
        return response

    def routes(self) -> list:
        return [(method, path, self._guard(handler)) for method, path, handler in (
            ('PUT', '/api/account/avatar', self.put),
            ('DELETE', '/api/account/avatar', self.delete),
            ('GET', '/api/users/{name}/avatar', self.get),
        )]
