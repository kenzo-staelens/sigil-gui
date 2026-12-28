from urllib.parse import quote

from sigil_ui.auth.access import AccessControl
from sigil_ui.auth.service import LINKS_COOKIE, MAX_LINK_TOKENS, SESSION_COOKIE, SESSION_TTL, AuthService
from sigil_ui.errors import not_found
from sigil_ui.web.guards import require_store
from sigil_ui.web.http import Request, Response, cookie_header, json_response, signed_out_response

LINK_TTL = 30 * 24 * 3600


class AuthHandlers:
    def __init__(self, auth: AuthService, access: AccessControl):
        self.auth = auth
        self.access = access

    def _me(self, request: Request) -> dict:
        who = request.principal
        enabled = self.auth.enabled
        return {
            'enabled': enabled, 'user': who.name if enabled else None,
            'role': who.role, 'can_create': who.is_signed_in, 'registration': enabled and self.auth.registration,
            'issues': enabled,
        }

    def me(self, request: Request) -> Response:
        return json_response(self._me(request))

    def _signed_in(self, request: Request, token: str, status: int = 200) -> Response:
        response = json_response({'ok': True}, status)
        response.headers['Set-Cookie'] = cookie_header(SESSION_COOKIE, token, max_age=SESSION_TTL, secure=request.secure)
        return response

    def _credentials(self, request: Request) -> tuple[str, str]:
        require_store(self.auth)  # sign-in off: 422
        body = request.json() or {}
        return str(body.get('username', '')), str(body.get('password', ''))

    def login(self, request: Request) -> Response:
        return self._signed_in(request, self.auth.login(*self._credentials(request), request.user_agent))

    def register(self, request: Request) -> Response:
        return self._signed_in(request, self.auth.register(*self._credentials(request), request.user_agent), 201)

    def logout(self, request: Request) -> Response:
        self.auth.logout(request.cookies.get(SESSION_COOKIE))
        return signed_out_response(request)

    def change_password(self, request: Request) -> Response:
        self.access.require_signed_in(request.principal)
        body = request.json() or {}
        self.auth.change_own_password(request.principal.name, str(body.get('current', '')), str(body.get('new', '')),
                                     keep_session=request.principal.session)
        return json_response({'ok': True})

    def reset_password(self, request: Request) -> Response:
        require_store(self.auth)  # sign-in off: 422
        body = request.json() or {}
        user = self.auth.redeem_reset(str(body.get('token', '')), str(body.get('password', '')))
        return json_response({'ok': True, 'user': user})

    def follow_link(self, request: Request) -> Response:
        """``/share/<token>``: remember the link in a cookie, then open the sigil it belongs to."""
        token = request.params['token']
        name = self.auth.store.sigil_for_link(token) if self.auth.store else None
        if not name:
            raise not_found('this link')
        known = [t for t in request.cookies.get(LINKS_COOKIE, '').split(',') if t and t != token]
        cookie = cookie_header(LINKS_COOKIE, ','.join([*known, token][-MAX_LINK_TOKENS:]), max_age=LINK_TTL,
                               secure=request.secure, same_site='Lax')
        return Response(302, b'', 'text/plain', {'Location': f'/#/sigil/{quote(name)}', 'Set-Cookie': cookie})

    def routes(self) -> list:
        return [
            ('GET', '/api/auth/me', self.me),
            ('POST', '/api/auth/login', self.login),
            ('POST', '/api/auth/register', self.register),
            ('POST', '/api/auth/logout', self.logout),
            ('PUT', '/api/auth/password', self.change_password),
            ('POST', '/api/auth/reset', self.reset_password),
            ('GET', '/share/{token}', self.follow_link),
        ]
