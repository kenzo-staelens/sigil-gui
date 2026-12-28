"""Account settings: /api/account/*. Every route needs a signed-in session cookie (see ``session_only``)."""

import tempfile
import zipfile

from sigil_ui.auth.preferences import bad_request
from sigil_ui.auth.service import AuthService
from sigil_ui.auth.store import AuthStore
from sigil_ui.errors import AppError
from sigil_ui.repository import Repository
from sigil_ui.store.archive import export_zip_into
from sigil_ui.web.guards import session_only
from sigil_ui.web.http import Request, Response, json_response, signed_out_response

EXPORT_SPOOL_BYTES = 8 * 1024 * 1024  # bigger exports go to a temp file, smaller ones stay in memory


class AccountHandlers:
    def __init__(self, auth: AuthService, repository: Repository):
        self.auth = auth
        self.repository = repository

    @property
    def store(self) -> AuthStore:
        assert self.auth.store is not None  # session_only guarantees a session, which only exists with accounts on
        return self.auth.store

    # -- overview and preferences ------------------------------------------------
    def overview(self, request: Request) -> Response:
        who = request.principal
        return json_response({'name': who.name, 'role': who.role, **self.store.summary(who.name),
                              'preferences': self.auth.preferences(who.name)})

    def set_preferences(self, request: Request) -> Response:
        return json_response(self.auth.update_preferences(request.principal.name, request.json()))

    def delete_account(self, request: Request) -> Response:
        body = request.json() or {}
        self.auth.delete_own_account(request.principal.name, str(body.get('password', '')))
        return signed_out_response(request)

    # -- sessions ----------------------------------------------------------------------
    def sessions(self, request: Request) -> Response:
        who = request.principal
        return json_response(self.store.sessions(who.name, who.session))

    def revoke_session(self, request: Request) -> Response:
        who = request.principal
        ref = request.params['id']
        self.store.revoke_session(who.name, ref)
        return signed_out_response(request) if ref == who.session else json_response({'ok': True})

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
        """Every sigil the caller owns, one top-level folder each. The zip is built whole in a spool, then sent from it."""
        user = request.principal.name
        present = set(self.repository.store.names())
        spool = tempfile.SpooledTemporaryFile(max_size=EXPORT_SPOOL_BYTES)
        with zipfile.ZipFile(spool, 'w', zipfile.ZIP_DEFLATED) as out:
            for name in (n for n in self.store.owned_sigils(user) if n in present):
                self._add_sigil(out, name)
        spool.seek(0)
        return Response(200, b'', 'application/zip',
                        {'Content-Disposition': f'attachment; filename="{user}-sigils.zip"'}, file=spool)

    def _add_sigil(self, out: zipfile.ZipFile, name: str) -> None:
        try:
            files = self.repository.store.read(name)
        except AppError as e:
            if e.status != 404:
                raise
            return  # deleted after the listing: left out
        export_zip_into(out, files, f'{name}/')

    def routes(self) -> list:
        return [(method, path, session_only(handler)) for method, path, handler in (
            ('GET', '/api/account', self.overview),
            ('PUT', '/api/account/preferences', self.set_preferences),
            ('DELETE', '/api/account', self.delete_account),
            ('GET', '/api/account/sessions', self.sessions),
            ('DELETE', '/api/account/sessions', self.revoke_others),
            ('DELETE', '/api/account/sessions/{id}', self.revoke_session),
            ('GET', '/api/account/tokens', self.tokens),
            ('POST', '/api/account/tokens', self.create_token),
            ('DELETE', '/api/account/tokens/{id}', self.delete_token),
            ('GET', '/api/account/export', self.export),
        )]
