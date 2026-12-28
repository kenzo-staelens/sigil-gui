from collections import Counter
from typing import Any

from sigil_ui.analysis.graph import build_graph, focus_graph
from sigil_ui.auth.access import AccessControl
from sigil_ui.auth.account_store import iso
from sigil_ui.auth.models import SigilMeta
from sigil_ui.errors import invalid, not_found
from sigil_ui.repository import Repository
from sigil_ui.search import page_of, search
from sigil_ui.store.web_export import web_export
from sigil_ui.web.handlers.collection_handlers import (_collection_request, _owner_team, _team_query, _team_request,
                                                       place_sigil, sigil_counts)
from sigil_ui.web.handlers.search_facets import MAX_FACETS, UNCOLLECTED  # noqa: F401 (re-export: tests)
from sigil_ui.web.handlers.search_facets import _facets, _in_collection, _of_team, _parse_id
from sigil_ui.web.http import Request, Response, json_response
from sigil_ui.web.params import DEFAULT_PER_PAGE, json_object, page_params

MAX_UPLOAD_BYTES = 25 * 1024 * 1024


class SigilHandlers:
    def __init__(self, repository: Repository, access: AccessControl):
        self.repository = repository
        self.access = access

    def _visible_summaries(self, request: Request, placed: dict[str, dict] | None = None,
                           summaries: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        who = request.principal
        if placed is None:
            placed = self.access.sigil_collections(who)
        if summaries is None:
            summaries = self.repository.summaries()
        names = [s['name'] for s in summaries]
        metas = self.access.store.metas(names) if self.access.store else {}  # one read for every row below
        listed = set(self.access.listed(who, names, metas))
        rows = [s for s in summaries if s['name'] in listed]
        used_by = Counter(e['to'] for e in build_graph(rows)['edges'] if not e['missing'])  # dependants among visible sigils only
        return [{**s, 'access': self.access.describe(who, s['name'], metas.get(s['name']) or SigilMeta.unmanaged(s['name'])),
                 'collection': placed.get(s['name']),
                 'collection_path': placed[s['name']]['path'] if s['name'] in placed else None,
                 'updated': iso(self.repository.store.stamp(s['name'])[1] / 1e9),
                 'used_by': used_by[s['name']]}
                for s in rows]

    def _scoped(self, request: Request, visible: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The visible sigils in the query's ``scope`` and ``team``."""
        scoped = [s for s in visible if self._in_scope(request, s, request.query.get('scope', 'all'))]
        if request.query.get('team'):
            scoped = _of_team(scoped, request.principal, request.query['team'])
        return scoped

    def _page_items(self, request: Request, found: list[dict[str, Any]],
                    summaries: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int, int]:
        """One page of ``found`` with its missing dependencies and open issue counts: (items, pages, per_page)."""
        page, per_page = page_params(request.query, DEFAULT_PER_PAGE)
        items, pages = page_of(found, page, per_page)
        existing = {s['name'] for s in summaries}  # all sigils, so unreadable ones are not reported missing
        items = [{**s, 'missing': [d for d in s['depends'] if d not in existing]} for s in items]
        if self.access.store:  # issues exist only with accounts on
            open_issues = self.access.store.issue_counts([s['name'] for s in items])
            items = [{**s, 'open_issues': open_issues[s['name']]} for s in items]
        return items, pages, per_page

    def _facets_for(self, request: Request, tree: list[dict], direct: dict[int, int], subtree: dict[int, int],
                    selected: str | None) -> tuple[list[dict[str, Any]], int]:
        """Collection facets for ``?cq=``; the selected collection and its ancestors are always among them."""
        chosen = None if not selected or selected == UNCOLLECTED else _parse_id(selected)
        return _facets(tree, direct, subtree, request.query.get('cq', ''), chosen)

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
        summaries = self.repository.summaries()
        scoped = self._scoped(request, self._visible_summaries(request, placed, summaries))
        direct, subtree = sigil_counts(tree, [s['collection']['id'] for s in scoped if s['collection']])
        selected = query.get('collection') if self.access.store else None
        if selected:
            scoped = _in_collection(tree, scoped, selected, query.get('include_sub', '1') != '0')
        found = search(scoped, query.get('q', ''))
        items, pages, per_page = self._page_items(request, found, summaries)
        facets, facets_total = self._facets_for(request, tree, direct, subtree, selected)
        return json_response({'items': items, 'total': len(found), 'pages': pages, 'per_page': per_page,
                              'collections': facets, 'collections_total': facets_total})

    def graph(self, request: Request) -> Response:
        graph = build_graph(self._visible_summaries(request))
        focus = request.query.get('focus')
        if not focus:
            return json_response(graph)
        found = focus_graph(graph, focus)
        if found is None:  # unknown or not viewable: the same answer, so nothing leaks
            raise not_found(f'sigil {focus!r}')
        return json_response(found)

    def _register(self, request: Request, name: str, body: dict[str, Any], make) -> Response:
        """Store a new sigil ``make()`` returns, owned by the actor (or the team and collection the body asks for)."""
        who = request.principal
        collection_id = _collection_request(self.access, body)
        team_id = _owner_team(self.access, who, _team_request(self.access, body), collection_id)
        view = make()
        self.access.created(who, name, team_id)  # private, owned by whoever created it (or by the team they chose)
        if collection_id is not None:
            place_sigil(self.access, who, name, collection_id)
        return json_response(self._with_access(request, view), 201)

    def create(self, request: Request) -> Response:
        who = request.principal
        self.access.require_signed_in(who)
        body = request.json() or {}
        name = body.get('name')
        if not isinstance(name, str):
            raise invalid('"name" is required')
        return self._register(request, name, body, lambda: self.repository.create(name))

    def _with_access(self, request: Request, view: dict[str, Any]) -> dict[str, Any]:
        who = request.principal
        name = view['name']
        return {**view, 'access': self.access.describe(who, name, self.access.meta(name)),
                'collection': self.access.sigil_collections(who).get(name)}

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
        return self._register(request, new_name, body, lambda: self.repository.fork(name, new_name))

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
        team_id = _owner_team(self.access, who, _team_query(self.access, request), None)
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

    def move_owner(self, request: Request) -> Response:
        return json_response(self.access.move_owner(request.principal, request.params['name'], json_object(request)))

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
            ('PUT', '/api/sigils/{name}/owner', self.move_owner),
        ]
