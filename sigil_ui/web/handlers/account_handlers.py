"""Account settings: /api/account/*. Every route needs a signed-in session cookie (see ``_guard``)."""

import io
import zipfile

from sigil_ui.auth.preferences import bad_request
from sigil_ui.auth.service import SESSION_COOKIE, AuthService
from sigil_ui.auth.store import AuthStore
from sigil_ui.errors import unauthorized
from sigil_ui.repository import Repository
from sigil_ui.web.http import Request, Response, cookie_header, json_response
from sigil_ui.web.router import Handler


class AccountHandlers:
    def __init__(self, auth: AuthService, repository: Repository):
        self.auth = auth
        self.repository = repository

    @property
    def store(self) -> AuthStore:
        assert self.auth.store is not None  # _guard guarantees a session, which only exists with accounts on
        return self.auth.store

    def _run_guarded(self, handler: Handler, request: Request) -> Response:
        """The one rule for this area: a session cookie. Basic auth and access tokens are not enough to manage an account."""
        if request.principal.session is None:
            raise unauthorized()
        return handler(request)

    def _guard(self, handler: Handler) -> Handler:
        return lambda request: self._run_guarded(handler, request)

    # -- overview and preferences ------------------------------------------------
    def overview(self, request: Request) -> Response:
        who = request.principal
        return json_response({'name': who.name, 'role': who.role, **self.store.summary(who.name),
                              'preferences': self.auth.update_preferences(who.name, {})})

    def set_preferences(self, request: Request) -> Response:
        return json_response(self.auth.update_preferences(request.principal.name, request.json()))

    # -- sessions ----------------------------------------------------------------------
    def sessions(self, request: Request) -> Response:
        who = request.principal
        return json_response(self.store.sessions(who.name, who.session))

    def _signed_out(self, request: Request) -> Response:
        response = json_response({'ok': True})
        response.headers['Set-Cookie'] = cookie_header(SESSION_COOKIE, '', max_age=0, secure=request.secure)
        return response

    def revoke_session(self, request: Request) -> Response:
        who = request.principal
        ref = request.params['id']
        self.store.revoke_session(who.name, ref)
        return self._signed_out(request) if ref == who.session else json_response({'ok': True})

    def revoke_others(self, request: Request) -> Response:
        if request.query.get('others') != '1':
            raise bad_request('use DELETE /api/account/sessions/{id}, or add ?others=1 to end every other session')
        who = request.principal
        return json_response({'ok': True, 'revoked': self.store.revoke_other_sessions(who.name, who.session)})

    # -- access tokens ------------------------------------------------------------------
    def tokens(self, request: Request) -> Response:
        return json_response(self.store.tokens(request.principal.name))

    def create_token(self, request: Request) -> Response:
        body = request.json()
        if not isinstance(body, dict):
            raise bad_request('send a json object with "name"')
        return json_response(self.auth.create_token(request.principal.name, body.get('name'), body.get('expires_days')), 201)

    def delete_token(self, request: Request) -> Response:
        self.store.delete_token(request.principal.name, request.params['id'])
        return json_response({'ok': True})

    # -- export ---------------------------------------------------------------------------
    def export(self, request: Request) -> Response:
        """Every sigil the caller owns, one top-level folder each."""
        user = request.principal.name
        present = set(self.repository.store.names())
        buffer = io.BytesIO()
        # ponytail: built in memory; stream to a temp file if accounts own hundreds of large sigils
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as out:
            for name in (n for n in self.store.owned_sigils(user) if n in present):
                self._add_sigil(out, name)
        return Response(200, buffer.getvalue(), 'application/zip',
                        {'Content-Disposition': f'attachment; filename="{user}-sigils.zip"'})

    def _add_sigil(self, out: zipfile.ZipFile, name: str) -> None:
        with zipfile.ZipFile(io.BytesIO(self.repository.export(name))) as single:
            for info in single.infolist():
                out.writestr(f'{name}/{info.filename}', single.read(info))

    def routes(self) -> list:
        return [(method, path, self._guard(handler)) for method, path, handler in (
            ('GET', '/api/account', self.overview),
            ('PUT', '/api/account/preferences', self.set_preferences),
            ('GET', '/api/account/sessions', self.sessions),
            ('DELETE', '/api/account/sessions', self.revoke_others),
            ('DELETE', '/api/account/sessions/{id}', self.revoke_session),
            ('GET', '/api/account/tokens', self.tokens),
            ('POST', '/api/account/tokens', self.create_token),
            ('DELETE', '/api/account/tokens/{id}', self.delete_token),
            ('GET', '/api/account/export', self.export),
        )]
