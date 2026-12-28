"""Teams: any account can create one and becomes its owner; owner and team admins manage the members."""

import logging

from sigil_ui.errors import forbidden, invalid
from sigil_ui.search import page_of, score, search

from . import policy
from .models import Principal
from .store import AuthStore

_logger = logging.getLogger(__name__)
ASSIGNABLE_ROLES = ('admin', 'member', 'viewer')  # the owner role only moves via transfer
ROLE_ORDER = {'owner': 0, 'admin': 1, 'member': 2, 'viewer': 3}
DETAIL_MEMBERS = 25
MAX_PER_PAGE = 100


def _roles(team: dict) -> dict[str, str]:
    return {m['name']: m['role'] for m in team['members']}


def _ordered(members: list[dict]) -> list[dict]:
    return sorted(members, key=lambda m: (ROLE_ORDER.get(m['role'], 3), m['name'].lower()))


def _paged(found: list[dict], page: int, per_page: int) -> dict:
    per_page = min(max(per_page, 1), MAX_PER_PAGE)
    items, pages = page_of(found, page, per_page)
    return {'items': items, 'total': len(found), 'pages': pages, 'per_page': per_page}


class TeamService:
    def __init__(self, store: AuthStore):
        self.store = store

    def _described(self, who: Principal, team: dict) -> dict:
        roles = _roles(team)
        return {**team, 'member_count': len(team['members']), 'can_manage': policy.can_manage_team(who, roles), 'is_owner': policy.is_team_owner(who, roles),
                'my_role': roles.get(who.name or '')}

    def mine(self, who: Principal) -> list[dict]:
        """The teams you belong to; site admins see all of them."""
        teams = self.store.teams(None if who.is_admin else who.name)
        return [self._described(who, t) for t in teams]

    def search(self, who: Principal, query: str, page: int, per_page: int) -> dict:
        """One page of your teams (all teams for site admins), ranked by name; no member lists."""
        teams = [{k: v for k, v in self._described(who, t).items() if k != 'members'}
                 for t in self.store.teams(None if who.is_admin else who.name)]
        return _paged(search(teams, query), page, per_page)

    def _visible(self, who: Principal, team_id: int) -> dict:
        team = self.store.team(team_id)
        if who.name not in _roles(team) and not who.is_admin:
            raise forbidden('you are not in this team')
        return team

    def detail(self, who: Principal, team_id: int) -> dict:
        """The team with its first members only; page through the rest with ``members``."""
        described = self._described(who, self._visible(who, team_id))
        members = _ordered(described['members'])
        return {**described, 'members': members[:DETAIL_MEMBERS], 'members_truncated': len(members) > DETAIL_MEMBERS}

    def members(self, who: Principal, team_id: int, query: str, page: int, per_page: int) -> dict:
        """Members in role order (owner, admins, members, then name); ``query`` filters by name, typo-tolerant."""
        found = _ordered(self._visible(who, team_id)['members'])
        if query.strip():
            found = [m for m in found if score(query, m, extra=()) is not None]
        return _paged(found, page, per_page)

    def _managed(self, who: Principal, team_id: int, *, owner_only: bool = False) -> dict:
        team = self.store.team(team_id)
        roles = _roles(team)
        if who.name not in roles and not who.is_admin:
            raise forbidden('you are not in this team')
        allowed = policy.is_team_owner(who, roles) if owner_only else policy.can_manage_team(who, roles)
        if not allowed:
            raise forbidden('only the team owner can do that' if owner_only else 'only team admins can do that')
        return team

    def create(self, who: Principal, name: str) -> int:
        name = name.strip()
        if not name:
            raise invalid('a team needs a name')
        assert who.name
        team_id = self.store.add_team(name, who.name)
        _logger.info('%s created team %s', who.name, name)
        return team_id

    def rename(self, who: Principal, team_id: int, name: str) -> None:
        self._managed(who, team_id, owner_only=True)
        if not name.strip():
            raise invalid('a team needs a name')
        self.store.rename_team(team_id, name.strip())

    def add_member(self, who: Principal, team_id: int, user: str, role: str = 'member') -> None:
        self._managed(who, team_id, owner_only=role not in ('member', 'viewer'))  # admins add members and viewers; only the owner adds admins
        if role not in ASSIGNABLE_ROLES:
            raise invalid(f'role must be one of {", ".join(ASSIGNABLE_ROLES)}')
        if self.store.team_roles(team_id).get(user) == 'owner':  # _managed above already proved the team exists
            raise invalid('the owner is already in the team')
        self.store.set_member(team_id, user, role)

    def set_role(self, who: Principal, team_id: int, user: str, role: str) -> None:
        team = self._managed(who, team_id, owner_only=True)
        if role not in ASSIGNABLE_ROLES:
            raise invalid(f'role must be one of {", ".join(ASSIGNABLE_ROLES)}')
        if user not in _roles(team) or _roles(team)[user] == 'owner':
            raise invalid('pick a member that is not the owner')
        self.store.set_member(team_id, user, role)

    def remove_member(self, who: Principal, team_id: int, user: str) -> None:
        team = self.store.team(team_id)
        roles = _roles(team)
        if user not in roles:
            return
        if roles[user] == 'owner':
            raise invalid('the owner cannot leave: transfer the team or delete it')
        leaving = user == who.name
        if not leaving:
            self._managed(who, team_id, owner_only=roles[user] == 'admin')
        self.store.remove_member(team_id, user)

    def transfer(self, who: Principal, team_id: int, user: str) -> None:
        self._managed(who, team_id, owner_only=True)
        self.store.transfer_team(team_id, user)
        _logger.info('team %s now owned by %s', team_id, user)

    def delete(self, who: Principal, team_id: int, transfer_to: str | None = None) -> None:
        self._managed(who, team_id, owner_only=True)
        self.store.delete_team(team_id, transfer_to)
