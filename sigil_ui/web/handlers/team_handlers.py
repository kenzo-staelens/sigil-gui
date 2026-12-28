"""Teams: create one, manage its members. Rights are decided in ``auth.teams.TeamService``."""

from sigil_ui.auth.access import AccessControl
from sigil_ui.auth.service import AuthService
from sigil_ui.auth.store import TeamOwnsSigils
from sigil_ui.auth.teams import TeamService
from sigil_ui.errors import invalid
from sigil_ui.web.http import Request, Response, json_response


def _int(text: str | None, default: int) -> int:
    try:
        return int(text) if text is not None else default
    except ValueError:
        raise invalid('page and per_page must be numbers') from None


class TeamHandlers:
    def __init__(self, auth: AuthService, access: AccessControl):
        self.auth = auth
        self.access = access

    def _service(self, request: Request) -> TeamService:
        self.access.require_signed_in(request.principal)
        if self.auth.store is None:
            raise invalid('sign-in is not enabled on this server')
        return TeamService(self.auth.store)

    @staticmethod
    def _team_id(request: Request) -> int:
        try:
            return int(request.params['id'])
        except ValueError as e:
            raise invalid('invalid team id') from e

    def _text(self, request: Request, key: str) -> str:
        value = (request.json() or {}).get(key, '')
        if not isinstance(value, str):
            raise invalid(f'"{key}" must be text')
        return value

    def mine(self, request: Request) -> Response:
        return json_response(self._service(request).mine(request.principal))

    def search(self, request: Request) -> Response:
        """?q=&page=&per_page= -> one page of your teams (every team for site admins)."""
        query = request.query
        return json_response(self._service(request).search(request.principal, query.get('q', ''),
                                                           _int(query.get('page'), 1), _int(query.get('per_page'), 20)))

    def detail(self, request: Request) -> Response:
        return json_response(self._service(request).detail(request.principal, self._team_id(request)))

    def members(self, request: Request) -> Response:
        query = request.query
        return json_response(self._service(request).members(request.principal, self._team_id(request), query.get('q', ''),
                                                            _int(query.get('page'), 1), _int(query.get('per_page'), 25)))

    def users(self, request: Request) -> Response:
        """?q= -> up to 8 usernames, to pick who to add to a team. Needs at least one character, so it is no user dump."""
        self._service(request)
        text = request.query.get('q', '').strip()
        return json_response(self.auth.store.search_users(text) if text else [])

    def create(self, request: Request) -> Response:
        team_id = self._service(request).create(request.principal, self._text(request, 'name'))
        return json_response({'id': team_id}, 201)

    def rename(self, request: Request) -> Response:
        self._service(request).rename(request.principal, self._team_id(request), self._text(request, 'name'))
        return json_response({'ok': True})

    def delete(self, request: Request) -> Response:
        """?transfer_to=<username> hands the team's sigils to that user; without it a team that owns sigils answers 409."""
        try:
            self._service(request).delete(request.principal, self._team_id(request), request.query.get('transfer_to') or None)
        except TeamOwnsSigils as e:
            return json_response({'error': e.message, 'sigils': e.sigils}, 409)
        return Response(204)

    def add_member(self, request: Request) -> Response:
        body = request.json() or {}
        self._service(request).add_member(request.principal, self._team_id(request), str(body.get('name', '')),
                                          str(body.get('role', 'member')))
        return json_response({'ok': True}, 201)

    def set_role(self, request: Request) -> Response:
        self._service(request).set_role(request.principal, self._team_id(request), request.params['user'],
                                        self._text(request, 'role'))
        return json_response({'ok': True})

    def remove_member(self, request: Request) -> Response:
        self._service(request).remove_member(request.principal, self._team_id(request), request.params['user'])
        return Response(204)

    def transfer(self, request: Request) -> Response:
        self._service(request).transfer(request.principal, self._team_id(request), self._text(request, 'name'))
        return json_response({'ok': True})

    def routes(self) -> list:
        return [
            ('GET', '/api/users', self.users),
            ('GET', '/api/teams', self.mine),
            ('GET', '/api/teams/search', self.search),
            ('GET', '/api/teams/{id}', self.detail),
            ('GET', '/api/teams/{id}/members', self.members),
            ('POST', '/api/teams', self.create),
            ('PUT', '/api/teams/{id}', self.rename),
            ('DELETE', '/api/teams/{id}', self.delete),
            ('POST', '/api/teams/{id}/members', self.add_member),
            ('PUT', '/api/teams/{id}/members/{user}', self.set_role),
            ('DELETE', '/api/teams/{id}/members/{user}', self.remove_member),
            ('PUT', '/api/teams/{id}/owner', self.transfer),
        ]
