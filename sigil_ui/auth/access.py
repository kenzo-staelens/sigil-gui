"""Applies the policy to named sigils and keeps their sharing records in step with the repository."""

import secrets

from sigil_ui.errors import forbidden, invalid, not_found, unauthorized

from . import policy
from .models import VISIBILITIES, Principal, SigilMeta
from .store import AuthStore


def _path(by_id: dict[int, dict], collection_id: int) -> str:
    """'Root / Child / Leaf' for a collection in ``by_id`` (ancestors outside it are left out)."""
    node = by_id[collection_id]
    names = [node['name']]
    while node['parent_id'] in by_id:
        node = by_id[node['parent_id']]
        names.append(node['name'])
    return ' / '.join(reversed(names))


class AccessControl:
    def __init__(self, store: AuthStore | None):
        self.store = store

    def meta(self, name: str) -> SigilMeta:
        return (self.store and self.store.meta(name)) or SigilMeta.unmanaged(name)

    # -- guards (not viewable looks the same as not existing) ------------------
    def viewable(self, who: Principal, name: str) -> SigilMeta:
        meta = self.meta(name)
        if not policy.can_view(who, meta):
            raise not_found(f'sigil {name!r}')
        return meta

    def editable(self, who: Principal, name: str) -> SigilMeta:
        meta = self.viewable(who, name)
        if not policy.can_edit(who, meta):
            raise forbidden('you can view this sigil but not change it')
        return meta

    def manageable(self, who: Principal, name: str) -> SigilMeta:
        meta = self.viewable(who, name)
        if not policy.can_manage(who, meta):
            raise forbidden('only the owner or an admin can do that')
        return meta

    def require_signed_in(self, who: Principal) -> None:
        if not who.is_signed_in:
            raise unauthorized()

    def people(self) -> dict[str, Principal]:
        """Every active account as a Principal with its team ids: the directory for mentions and assignees."""
        assert self.store is not None
        roles: dict[str, dict[int, str]] = {}
        for team in self.store.teams():
            for member in team['members']:
                roles.setdefault(member['name'], {})[team['id']] = member['role']
        return {u.name: Principal(u.name, u.role, frozenset(roles.get(u.name, {})), team_roles=roles.get(u.name, {}))
                for u in self.store.users() if not u.disabled}

    # -- listing --------------------------------------------------------------
    def listed(self, who: Principal, names: list[str]) -> list[str]:
        everything = self.store.all_meta() if self.store else {}
        return [n for n in names if policy.is_listed(who, everything.get(n) or SigilMeta.unmanaged(n))]

    def _team_ref(self, team_id: int | None) -> dict | None:
        # ponytail: one teams() load per team-owned sigil in a list; batch it if team-owned sigils get numerous
        if team_id is None:
            return None
        return {'id': team_id, 'name': self.store.team(team_id)['name']}

    def describe(self, who: Principal, name: str) -> dict:
        meta = self.meta(name)
        return {
            'owner': meta.owner, 'created_by': meta.owner, 'owner_team': self._team_ref(meta.owner_team),
            'visibility': meta.visibility, 'hidden': meta.hidden,
            'shared_by_link': bool(meta.link_token),
            'edit': policy.can_edit(who, meta), 'manage': policy.can_manage(who, meta),
        }

    # -- collections (a label only: never changes who may see a sigil) ----------
    def collection_tree(self, who: Principal) -> list[dict]:
        """Collections ``who`` may view, in tree order. Empty with accounts off."""
        if self.store is None:
            return []
        return self.store.collections(who.name, who.team_ids, who.is_admin)

    def sigil_collections(self, who: Principal, tree: list[dict] | None = None) -> dict[str, dict]:
        """Sigil name -> {id, name, path} for sigils in a collection ``who`` may view; other sigils are absent."""
        if self.store is None:
            return {}
        tree = self.collection_tree(who) if tree is None else tree
        by_id = {c['id']: c for c in tree}
        return {sigil: {'id': cid, 'name': by_id[cid]['name'], 'path': _path(by_id, cid)}
                for sigil, cid in self.store.collection_of_sigils().items() if cid in by_id}

    # -- lifecycle ------------------------------------------------------------
    def created(self, who: Principal, name: str, owner_team: int | None = None) -> None:
        if self.store:
            self.store.save_meta(SigilMeta(name, owner=who.name, visibility='private', owner_team=owner_team))

    def renamed(self, old: str, new: str) -> None:
        if self.store:
            self.store.rename_meta(old, new)

    def removed(self, name: str) -> None:
        if self.store:
            self.store.delete_meta(name)

    def _shareable_team(self, who: Principal, requested, current: frozenset[int]) -> frozenset[int]:
        """The one team to share with: one you belong to (or the one it already is shared with)."""
        if not isinstance(requested, int) or isinstance(requested, bool):
            raise invalid('"team_id" must be a team id')
        if requested not in who.team_ids and requested not in current:
            raise invalid('pick one of your teams')
        return frozenset({requested})

    def _pickable_teams(self, who: Principal, current: frozenset[int]) -> list[dict]:
        assert self.store is not None
        return [{'id': t['id'], 'name': t['name']} for t in self.store.teams()
                if t['id'] in who.team_ids or t['id'] in current]

    # -- sharing --------------------------------------------------------------
    def sharing(self, who: Principal, name: str) -> dict:
        meta = self.manageable(who, name)
        team = self._team_ref(meta.owner_team)
        owner = {'type': 'team', **team} if team else {'type': 'user', 'id': meta.owner, 'name': meta.owner}
        return {'owner': owner, 'created_by': meta.owner,
                'visibility': meta.visibility, 'team_id': next(iter(meta.team_ids), None),
                'teams': self._pickable_teams(who, meta.team_ids), 'hidden': meta.hidden, 'link_token': meta.link_token}

    def set_sharing(self, who: Principal, name: str, body: dict) -> dict:
        meta = self.manageable(who, name)
        assert self.store is not None
        visibility = body.get('visibility', meta.visibility)
        if visibility not in VISIBILITIES:
            raise invalid(f'visibility must be one of {", ".join(VISIBILITIES)}')
        if meta.owner_team is not None:  # team-owned: the team is the audience, so no 'team' level and no team_id
            if visibility == 'team' or body.get('team_id') is not None:
                raise invalid('a team-owned sigil is private (its team) or public: no team sharing')
            team_ids = frozenset()
            owner = meta.owner  # authorship stays with the creator; never reassigned here
        else:
            team_ids = self._shareable_team(who, body.get('team_id'), meta.team_ids) if visibility == 'team' else frozenset()
            owner = meta.owner or who.name
        link = meta.link_token
        if body.get('link') is False:
            link = None
        elif body.get('link') is True and (not link or body.get('rotate')):
            link = secrets.token_urlsafe(24)
        self.store.save_meta(SigilMeta(name, owner, visibility, team_ids,
                                       bool(body.get('hidden', meta.hidden)), link, meta.owner_team))
        return self.sharing(who, name)
