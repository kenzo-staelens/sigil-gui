"""Collections: /api/collections* and the sigil assignment /api/sigils/{name}/collection.

Rights are decided in ``auth/policy.py``. A collection the actor cannot view answers 404, like a missing one.
With accounts off there are no collections: every route here answers 404.
"""

from typing import Any

from sigil_ui.auth import policy
from sigil_ui.auth.access import AccessControl
from sigil_ui.auth.collection_store import CollectionNotEmpty
from sigil_ui.auth.models import Principal
from sigil_ui.errors import forbidden, invalid, not_found
from sigil_ui.repository import Repository
from sigil_ui.web.guards import require_store
from sigil_ui.web.http import Request, Response, json_response
from sigil_ui.web.params import id_field, json_object

LIMIT = 200  # default and maximum page size of /api/collections


def _lookup(tree: list[dict], collection_id: int | None) -> dict | None:
    return next((c for c in tree if c['id'] == collection_id), None)


def _require(tree: list[dict], collection_id: int) -> dict:
    found = _lookup(tree, collection_id)
    if found is None:
        raise not_found('collection')
    return found


def _path_id(request: Request) -> int:
    try:
        return int(request.params['id'])
    except ValueError:
        raise not_found('collection') from None


def sigil_counts(tree: list[dict], placed: list[int]) -> tuple[dict[int, int], dict[int, int]]:
    """(sigils directly in each collection, sigils in each collection or below), from one collection id per sigil."""
    parent = {c['id']: c['parent_id'] for c in tree}
    direct: dict[int, int] = {}
    subtree: dict[int, int] = {}
    for cid in placed:
        direct[cid] = direct.get(cid, 0) + 1
        node = cid
        while node in parent:
            subtree[node] = subtree.get(node, 0) + 1
            node = parent[node]
    return direct, subtree


def check_team_fits(owner_team: int | None, collection_owner: dict) -> None:
    """A team-owned sigil goes only into a collection of its own team (a personal sigil may go wherever its rights allow)."""
    if owner_team is not None and (collection_owner['type'] != 'team' or collection_owner['id'] != owner_team):
        raise invalid('a team-owned sigil can only go in a collection of its team')


def place_sigil(access: AccessControl, who: Principal, name: str, collection_id: int | None) -> None:
    """Put sigil ``name`` into a collection, or take it out (``None``), with the rights of the policy."""
    meta = access.viewable(who, name)
    tree = access.collection_tree(who)
    if collection_id is None:
        current = _lookup(tree, access.store.collection_of_sigils().get(name))
        if current is None:
            allowed = policy.can_manage(who, meta)
        else:
            allowed = policy.can_unassign_sigil(who, current['owner'], access.owner_roles(current['owner']), meta)
        if not allowed:
            raise forbidden('you cannot take this sigil out of its collection')
        access.store.set_sigil_collection(name, None)
        return
    item = _require(tree, collection_id)
    check_team_fits(meta.owner_team, item['owner'])
    if not policy.can_use_collection(who, item['owner'], access.owner_roles(item['owner']), meta):
        raise forbidden('you can only put a sigil you manage into this collection')
    access.store.set_sigil_collection(name, collection_id)


def _collection_request(access: AccessControl, body: dict[str, Any]) -> int | None:
    """The ``collection_id`` a request asks for; ignored with accounts off (there are no collections)."""
    if access.store is None:
        return None
    return id_field(body.get('collection_id'), 'collection_id')


def _owner_team(access: AccessControl, who: Principal, requested: int | None, collection_id: int | None) -> int | None:
    """Team that will own a new sigil: the requested team, else the collection's team, else None (the user).

    Checks the actor is in the team and that the collection fits (a team sigil needs its team's collection).
    Accounts off: always None.
    """
    if access.store is None:
        return None
    if requested is not None and not policy.writes_in(who, requested):
        raise forbidden('you are not in that team' if requested not in who.team_ids else 'you can only read in that team')
    if collection_id is None:
        return requested
    owner = access.usable_collection(who, collection_id)['owner']
    team_id = requested if requested is not None else (owner['id'] if owner['type'] == 'team' else None)
    check_team_fits(team_id, owner)
    return team_id


def _team_request(access: AccessControl, body: dict[str, Any]) -> int | None:
    """The ``owner_team`` a JSON body asks for; ignored with accounts off."""
    if access.store is None:
        return None
    return id_field(body.get('owner_team'), 'owner_team', 'team id')


def _team_query(access: AccessControl, request: Request) -> int | None:
    """The ``owner_team`` query parameter of an import; ignored with accounts off."""
    raw = request.query.get('owner_team')
    if not raw or access.store is None:
        return None
    try:
        return int(raw)
    except ValueError:
        raise invalid('owner_team must be a team id') from None


class CollectionHandlers:
    def __init__(self, repository: Repository, access: AccessControl):
        self.repository = repository
        self.access = access

    def _store(self) -> None:
        require_store(self.access, 'collections')

    def _listed_placements(self, who: Principal) -> list[int]:
        """Collection id of every sigil the actor can list (counts never include sigils they cannot see)."""
        names = [s['name'] for s in self.repository.summaries()]
        listed = set(self.access.listed(who, names))
        return [cid for name, cid in self.access.store.collection_of_sigils().items() if name in listed]

    def _entries(self, who: Principal, tree: list[dict]) -> list[dict]:
        direct, subtree = sigil_counts(tree, self._listed_placements(who))
        entries = []
        for c in tree:
            owner_roles = self.access.owner_roles(c['owner'])
            entries.append({**c,
                            'can_manage': policy.can_manage_collection(who, c['owner'], owner_roles),
                            'can_use': policy.can_use_collection(who, c['owner'], owner_roles),
                            'sigil_count': direct.get(c['id'], 0),
                            'subtree_count': subtree.get(c['id'], 0)})
        return entries

    def _one(self, who: Principal, collection_id: int) -> dict:
        return _require(self._entries(who, self.access.collection_tree(who)), collection_id)

    def list(self, request: Request) -> Response:
        self._store()
        who = request.principal
        needle = request.query.get('q', '').strip().lower()
        found = [e for e in self._entries(who, self.access.collection_tree(who)) if needle in e['name'].lower()]
        try:
            limit = int(request.query.get('limit', LIMIT))
        except ValueError:
            raise invalid('limit must be a number') from None
        limit = min(max(limit, 1), LIMIT)
        return json_response({'items': found[:limit], 'total': len(found)})

    def get(self, request: Request) -> Response:
        self._store()
        collection_id = _path_id(request)
        entry = self._one(request.principal, collection_id)
        return json_response({**entry, 'ancestors': self.access.store.collection_ancestors(collection_id)})

    def create(self, request: Request) -> Response:
        self._store()
        who = request.principal
        self.access.require_signed_in(who)
        body = json_object(request)
        parent_id = id_field(body.get('parent_id'), 'parent_id')
        team_id = id_field(body.get('owner_team'), 'owner_team')
        if parent_id is not None:  # a sub-collection always has its parent's owner (owner_team is ignored)
            owner = _require(self.access.collection_tree(who), parent_id)['owner']
        elif team_id is not None:
            self.access.store.team(team_id)  # 404 for an unknown team
            owner = {'type': 'team', 'id': team_id}
        else:
            owner = {'type': 'user', 'id': who.name}
        if not policy.can_manage_collection(who, owner, self.access.owner_roles(owner)):
            raise forbidden('only the team owner or an admin can add collections there')
        owner_user, owner_team = (owner['id'], None) if owner['type'] == 'user' else (None, owner['id'])
        new_id = self.access.store.add_collection(body.get('name'), parent_id, owner_user, owner_team,
                                                  body.get('description', ''))
        return json_response(self._one(who, new_id), 201)

    def update(self, request: Request) -> Response:
        self._store()
        who = request.principal
        collection_id = _path_id(request)
        item = _require(self.access.collection_tree(who), collection_id)
        if not policy.can_manage_collection(who, item['owner'], self.access.owner_roles(item['owner'])):
            raise forbidden('only the owner or an admin can change this collection')
        body = json_object(request)
        changes = {key: body[key] for key in ('name', 'description') if key in body}
        if 'parent_id' in body:
            changes['parent_id'] = id_field(body['parent_id'], 'parent_id')
        self.access.store.update_collection(collection_id, **changes)
        return json_response(self._one(who, collection_id))

    def delete(self, request: Request) -> Response:
        self._store()
        who = request.principal
        collection_id = _path_id(request)
        item = _require(self.access.collection_tree(who), collection_id)
        if not policy.can_manage_collection(who, item['owner'], self.access.owner_roles(item['owner'])):
            raise forbidden('only the owner or an admin can delete this collection')
        cascade = request.query.get('cascade') in ('1', 'true')
        try:
            self.access.store.delete_collection(collection_id, cascade)
        except CollectionNotEmpty as e:
            return json_response({'error': e.message, 'children': e.children, 'sigils': e.sigils}, 409)
        return Response(204)

    def set_sigil_collection(self, request: Request) -> Response:
        self._store()
        who = request.principal
        name = request.params['name']
        body = json_object(request)
        if 'collection_id' not in body:
            raise invalid('"collection_id" is required')
        place_sigil(self.access, who, name, id_field(body['collection_id'], 'collection_id'))
        return json_response({'collection': self.access.sigil_collections(who).get(name)})

    def routes(self) -> list:
        return [
            ('GET', '/api/collections', self.list),
            ('POST', '/api/collections', self.create),
            ('GET', '/api/collections/{id}', self.get),
            ('PATCH', '/api/collections/{id}', self.update),
            ('DELETE', '/api/collections/{id}', self.delete),
            ('PUT', '/api/sigils/{name}/collection', self.set_sigil_collection),
        ]
