from typing import Any

from sigil_ui.analysis.graph import build_graph
from sigil_ui.auth.access import AccessControl
from sigil_ui.auth.models import Principal
from sigil_ui.errors import forbidden, invalid
from sigil_ui.repository import Repository
from sigil_ui.search import page_of, search
from sigil_ui.store.web_export import web_export
from sigil_ui.web.handlers.collection_handlers import check_team_fits, place_sigil, sigil_counts, usable_collection
from sigil_ui.web.http import Request, Response, json_response

MAX_UPLOAD_BYTES = 25 * 1024 * 1024
DEFAULT_PER_PAGE, MAX_PER_PAGE = 20, 100
MAX_FACETS = 30
UNCOLLECTED = '__none__'  # value of the ``collection`` query parameter for sigils in no collection


def _int(text: str | None, default: int) -> int:
    try:
        return int(text) if text is not None else default
    except ValueError:
        raise invalid('page and per_page must be numbers') from None


def _parse_id(text: str | None) -> int | None:
    try:
        return int(text) if text is not None else None
    except ValueError:
        return None


def _parent_map(tree: list[dict]) -> dict[int, int | None]:
    return {c['id']: c['parent_id'] for c in tree}


def _chain(parent: dict[int, int | None], collection_id: int | None) -> set[int]:
    """``collection_id`` and its ancestors (empty when it is not in ``parent``)."""
    found: set[int] = set()
    while collection_id in parent:
        found.add(collection_id)
        collection_id = parent[collection_id]
    return found


def _facets(tree: list[dict], direct: dict[int, int], subtree: dict[int, int], needle: str,
            selected: int | None) -> tuple[list[dict[str, Any]], int]:
    """Collection facets in tree order. ``needle`` keeps the matches and their ancestors (``context``).

    The selected collection and its ancestors always stay. Past MAX_FACETS the shallowest go first.
    """
    parent = _parent_map(tree)
    needle = needle.strip().lower()
    matches = {c['id'] for c in tree if needle in c['name'].lower()}
    keep: set[int] = set()
    for match in matches:
        keep |= _chain(parent, match)
    chain = _chain(parent, selected)
    order = {c['id']: i for i, c in enumerate(tree)}
    depth = {c['id']: c['depth'] for c in tree}
    roots_first = sorted(keep | chain, key=lambda cid: (depth[cid], order[cid]))
    picked = set(roots_first[:MAX_FACETS]) | chain
    items = []
    for c in tree:
        if c['id'] not in picked:
            continue
        item: dict[str, Any] = {'id': c['id'], 'name': c['name'], 'parent_id': c['parent_id'], 'depth': c['depth'],
                                'count': direct.get(c['id'], 0), 'subtree_count': subtree.get(c['id'], 0),
                                'owner': c['owner']}
        if c['id'] not in matches:
            item['context'] = True
        items.append(item)
    return items, len(keep)


def _in_collection(tree: list[dict], scoped: list[dict[str, Any]], selected: str, include_sub: bool) -> list[dict[str, Any]]:
    """Sigils of the ``collection`` query value: one collection (and below it), or ``__none__``."""
    if selected == UNCOLLECTED:
        return [s for s in scoped if s['collection'] is None]
    collection_id = _parse_id(selected)
    parent = _parent_map(tree)
    if collection_id not in parent:  # unknown or not viewable: nothing, and nothing leaks
        return []
    wanted = {cid for cid in parent if collection_id in (_chain(parent, cid) if include_sub else {cid})}
    return [s for s in scoped if s['collection'] and s['collection']['id'] in wanted]


def _of_team(scoped: list[dict[str, Any]], who: Principal, text: str) -> list[dict[str, Any]]:
    """Sigils team-owned by team ``text``; nothing unless the actor is a member of that team."""
    team_id = _parse_id(text)
    if team_id is None or team_id not in who.team_ids:
        return []
    return [s for s in scoped if s['access']['owner_team'] and s['access']['owner_team']['id'] == team_id]


class SigilHandlers:
    def __init__(self, repository: Repository, access: AccessControl):
        self.repository = repository
        self.access = access

    def _visible_summaries(self, request: Request, placed: dict[str, dict] | None = None) -> list[dict[str, Any]]:
        who = request.principal
        if placed is None:
            placed = self.access.sigil_collections(who)
        summaries = self.repository.summaries()
        listed = set(self.access.listed(who, [s['name'] for s in summaries]))
        return [{**s, 'access': self.access.describe(who, s['name']), 'collection': placed.get(s['name']),
                 'collection_path': placed[s['name']]['path'] if s['name'] in placed else None}
                for s in summaries if s['name'] in listed]

    def list(self, request: Request) -> Response:
        return json_response(self._visible_summaries(request))

    def _in_scope(self, request: Request, summary: dict[str, Any], scope: str) -> bool:
        access, who = summary['access'], request.principal
        me, team = who.name, access['owner_team']
        in_my_team = bool(team) and team['id'] in who.team_ids
        if self.access.store is None or scope == 'all':  # sign-in off: one trusted user, everything is theirs
            return True
        if scope == 'dashboard':  # what is yours or shared with your teams; other people's global sigils are for Explore
            return access['owner'] == me or access['visibility'] == 'team' or in_my_team
        if scope == 'mine':
            return access['owner'] == me and not team
        if scope == 'shared':
            return (access['owner'] != me and access['visibility'] == 'team') or in_my_team
        if scope == 'explore':
            return access['visibility'] == 'public'
        raise invalid('scope must be all, dashboard, mine, shared or explore')

    def search(self, request: Request) -> Response:
        """?scope=&q=&collection=&include_sub=&cq=&page=&per_page= -> one page of sigils plus the collection facets."""
        who = request.principal
        query = request.query
        tree = self.access.collection_tree(who)
        placed = self.access.sigil_collections(who, tree)
        scoped = [s for s in self._visible_summaries(request, placed) if self._in_scope(request, s, query.get('scope', 'all'))]
        if query.get('team'):
            scoped = _of_team(scoped, who, query['team'])
        direct, subtree = sigil_counts(tree, [s['collection']['id'] for s in scoped if s['collection']])
        selected = query.get('collection') if self.access.store else None
        if selected:
            scoped = _in_collection(tree, scoped, selected, query.get('include_sub', '1') != '0')
        found = search(scoped, query.get('q', ''))
        per_page = min(max(_int(query.get('per_page'), DEFAULT_PER_PAGE), 1), MAX_PER_PAGE)
        items, pages = page_of(found, _int(query.get('page'), 1), per_page)
        existing = {s['name'] for s in self.repository.summaries()}  # all sigils, so unreadable ones are not reported missing
        items = [{**s, 'missing': [d for d in s['depends'] if d not in existing]} for s in items]
        if self.access.store:  # issues exist only with accounts on
            open_issues = self.access.store.issue_counts([s['name'] for s in items])
            items = [{**s, 'open_issues': open_issues[s['name']]} for s in items]
        chosen = None if not selected or selected == UNCOLLECTED else _parse_id(selected)
        facets, facets_total = _facets(tree, direct, subtree, query.get('cq', ''), chosen)
        return json_response({'items': items, 'total': len(found), 'pages': pages, 'per_page': per_page,
                              'collections': facets, 'collections_total': facets_total})

    def graph(self, request: Request) -> Response:
        return json_response(build_graph(self._visible_summaries(request)))

    def _collection_request(self, body: dict[str, Any]) -> int | None:
        """The ``collection_id`` a request asks for; ignored with accounts off (there are no collections)."""
        value = body.get('collection_id')
        if value is None or self.access.store is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int):
            raise invalid('"collection_id" must be a collection id')
        return value

    def _owner_team(self, who: Principal, requested: int | None, collection_id: int | None) -> int | None:
        """Team that will own a new sigil: the requested team, else the collection's team, else None (the user).

        Checks the actor is in the team and that the collection fits (a team sigil needs its team's collection).
        Accounts off: always None.
        """
        if self.access.store is None:
            return None
        if requested is not None and requested not in who.team_ids:
            raise forbidden('you are not in that team')
        if collection_id is None:
            return requested
        owner = usable_collection(self.access, who, collection_id)['owner']
        team_id = requested if requested is not None else (owner['id'] if owner['type'] == 'team' else None)
        check_team_fits(team_id, owner)
        return team_id

    def _team_request(self, body: dict[str, Any]) -> int | None:
        """The ``owner_team`` a JSON body asks for; ignored with accounts off."""
        value = body.get('owner_team')
        if value is None or self.access.store is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int):
            raise invalid('"owner_team" must be a team id')
        return value

    def _team_query(self, request: Request) -> int | None:
        """The ``owner_team`` query parameter of an import; ignored with accounts off."""
        raw = request.query.get('owner_team')
        if not raw or self.access.store is None:
            return None
        try:
            return int(raw)
        except ValueError:
            raise invalid('owner_team must be a team id') from None

    def create(self, request: Request) -> Response:
        who = request.principal
        self.access.require_signed_in(who)
        body = request.json() or {}
        name = body.get('name')
        if not isinstance(name, str):
            raise invalid('"name" is required')
        collection_id = self._collection_request(body)
        team_id = self._owner_team(who, self._team_request(body), collection_id)
        created = self.repository.create(name)
        self.access.created(who, name, team_id)
        if collection_id is not None:
            place_sigil(self.access, who, name, collection_id)
        return json_response(self._with_access(request, created), 201)

    def _with_access(self, request: Request, view: dict[str, Any]) -> dict[str, Any]:
        who = request.principal
        return {**view, 'access': self.access.describe(who, view['name']),
                'collection': self.access.sigil_collections(who).get(view['name'])}

    def get(self, request: Request) -> Response:
        name = request.params['name']
        self.access.viewable(request.principal, name)
        return json_response(self._with_access(request, self.repository.get(name)))

    def save(self, request: Request) -> Response:
        name = request.params['name']
        self.access.editable(request.principal, name)
        body = request.json() or {}
        if not isinstance(body.get('view'), dict):
            raise invalid('"view" is required')
        result = self.repository.save(name, body['view'], body.get('revision'))
        new_name = result['view']['name']
        if new_name != name:
            self.access.renamed(name, new_name)  # also moves the sigil's collection assignment
        result['view'] = self._with_access(request, result['view'])
        return json_response(result)

    def delete(self, request: Request) -> Response:
        name = request.params['name']
        self.access.manageable(request.principal, name)
        self.repository.delete(name)
        self.access.removed(name)  # also drops the collection assignment
        return Response(204)

    def validate(self, request: Request) -> Response:
        name = request.params['name']
        self.access.editable(request.principal, name)
        view = request.json()
        if not isinstance(view, dict):
            raise invalid('a sigil view is required')
        return json_response(self.repository.validate(name, view))

    def fork(self, request: Request) -> Response:
        name = request.params['name']
        who = request.principal
        self.access.require_signed_in(who)
        self.access.viewable(who, name)
        body = request.json() or {}
        new_name = body.get('name')
        if not isinstance(new_name, str):
            raise invalid('"name" is required')
        collection_id = self._collection_request(body)
        team_id = self._owner_team(who, self._team_request(body), collection_id)
        forked = self.repository.fork(name, new_name)
        self.access.created(who, new_name, team_id)  # private, owned by whoever forked (or by the team they chose)
        if collection_id is not None:
            place_sigil(self.access, who, new_name, collection_id)
        return json_response(self._with_access(request, forked), 201)

    def export(self, request: Request) -> Response:
        name = request.params['name']
        self.access.viewable(request.principal, name)
        return Response(
            200,
            self.repository.export(name),
            'application/zip',
            {'Content-Disposition': f'attachment; filename="{name}.zip"'},
        )

    def export_web(self, request: Request) -> Response:
        name = request.params['name']
        self.access.viewable(request.principal, name)
        data = web_export(name, request.query.get('base', ''))
        return Response(200, data, 'application/zip', {'Content-Disposition': f'attachment; filename="{name}-web.zip"'})

    def import_archive(self, request: Request) -> Response:
        who = request.principal
        self.access.require_signed_in(who)
        if len(request.body) > MAX_UPLOAD_BYTES:
            raise invalid('archive is too large')
        overwrite = request.query.get('overwrite') == '1'
        team_id = self._owner_team(who, self._team_query(request), None)
        # overwriting someone else's sigil needs the same right as editing it
        name = self.repository.archive_name(request.body)
        if overwrite and self.repository.store.exists(name):
            self.access.editable(who, name)
        imported = self.repository.import_archive(request.body, overwrite)
        if not self.access.store or not self.access.store.meta(name):
            self.access.created(who, name, team_id)
        return json_response(self._with_access(request, imported), 201)

    def get_sharing(self, request: Request) -> Response:
        return json_response(self.access.sharing(request.principal, request.params['name']))

    def set_sharing(self, request: Request) -> Response:
        body = request.json()
        if not isinstance(body, dict):
            raise invalid('sharing settings are required')
        return json_response(self.access.set_sharing(request.principal, request.params['name'], body))

    def routes(self) -> list:
        return [
            ('GET', '/api/sigils', self.list),
            ('GET', '/api/search', self.search),
            ('GET', '/api/graph', self.graph),
            ('POST', '/api/sigils', self.create),
            ('POST', '/api/import', self.import_archive),
            ('GET', '/api/sigils/{name}', self.get),
            ('PUT', '/api/sigils/{name}', self.save),
            ('DELETE', '/api/sigils/{name}', self.delete),
            ('POST', '/api/sigils/{name}/validate', self.validate),
            ('POST', '/api/sigils/{name}/fork', self.fork),
            ('GET', '/api/sigils/{name}/export', self.export),
            ('GET', '/api/sigils/{name}/export-web', self.export_web),
            ('GET', '/api/sigils/{name}/sharing', self.get_sharing),
            ('PUT', '/api/sigils/{name}/sharing', self.set_sharing),
        ]
