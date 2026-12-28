"""Account administration for site admins (teams live in team_handlers)."""

from sigil_ui.auth.access import AccessControl
from sigil_ui.auth.service import AuthService, check_username
from sigil_ui.errors import forbidden, invalid
from sigil_ui.web.http import Request, Response, json_response


class AdminHandlers:
    def __init__(self, auth: AuthService, access: AccessControl):
        self.auth = auth
        self.access = access

    def _admin_only(self, request: Request):
        self.access.require_signed_in(request.principal)
        if not request.principal.is_admin:
            raise forbidden('administrators only')
        if self.auth.store is None:
            raise invalid('sign-in is not enabled on this server')
        return self.auth.store

    def users(self, request: Request) -> Response:
        store = self._admin_only(request)
        return json_response([{'name': u.name, 'role': u.role, 'disabled': u.disabled} for u in store.users()])

    def create_user(self, request: Request) -> Response:
        self._admin_only(request)
        body = request.json() or {}
        self.auth.create_user(str(body.get('name', '')), str(body.get('password', '')), body.get('role', 'user'))
        return json_response({'ok': True}, 201)

    def update_user(self, request: Request) -> Response:
        store = self._admin_only(request)
        name = request.params['name']
        body = request.json() or {}
        demoting = body.get('role') == 'user' or body.get('disabled') is True
        if name == request.principal.name and demoting:
            raise invalid('you cannot demote or disable your own account')
        if body.get('password'):
            self.auth.set_password(name, str(body['password']))
        store.update_user(name, role=body.get('role'), disabled=body.get('disabled'))
        return json_response({'ok': True})

    def delete_user(self, request: Request) -> Response:
        store = self._admin_only(request)
        name = request.params['name']
        if name == request.principal.name:
            raise invalid('you cannot delete your own account')
        store.delete_user(check_username(name))
        return Response(204)

    def routes(self) -> list:
        return [
            ('GET', '/api/admin/users', self.users),
            ('POST', '/api/admin/users', self.create_user),
            ('PUT', '/api/admin/users/{name}', self.update_user),
            ('DELETE', '/api/admin/users/{name}', self.delete_user),
        ]
