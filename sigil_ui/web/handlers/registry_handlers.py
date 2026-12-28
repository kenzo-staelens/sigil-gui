"""Read-only "web datasource": the repository as plain files over HTTP.

    GET /registry/index.json            sigils and their dependencies
    GET /registry/<name>/files.json     every file of one sigil
    GET /registry/<name>/<path>         one raw file (manifest.yml, yml/x.yml, ...)
    GET /registry/<name>.zip            the whole sigil

Visibility rules apply: anonymous clients see public sigils, ``?token=<link token>`` unlocks one
link-shared sigil, HTTP basic auth with an account unlocks what that account may see.
``sigil_ui/client/web_source.py`` is the matching sigil ``DataSource``.
"""

from sigil_ui.auth.access import AccessControl
from sigil_ui.errors import not_found
from sigil_ui.repository import Repository
from sigil_ui.web.http import Request, Response, json_response, text_response


class RegistryHandlers:
    def __init__(self, repository: Repository, access: AccessControl):
        self.repository = repository
        self.access = access

    def index(self, request: Request) -> Response:
        summaries = [s for s in self.repository.summaries() if not s['broken']]
        listed = set(self.access.listed(request.principal, [s['name'] for s in summaries]))
        return json_response(
            {s['name']: {k: s[k] for k in ('version', 'description', 'depends')} for s in summaries if s['name'] in listed}
        )

    def _files(self, request: Request) -> dict[str, str]:
        name = request.params['name']
        self.access.viewable(request.principal, name)
        return self.repository.files(name)

    def listing(self, request: Request) -> Response:
        return json_response(sorted(self._files(request)))

    def file(self, request: Request) -> Response:
        path = request.params['path']
        files = self._files(request)
        if path not in files:
            raise not_found(path)
        return text_response(files[path])

    def archive(self, request: Request) -> Response:
        name = request.params['name']
        self.access.viewable(request.principal, name)
        return Response(200, self.repository.export(name), 'application/zip')

    def routes(self) -> list:
        return [
            ('GET', '/registry/index.json', self.index),
            ('GET', '/registry/{name}.zip', self.archive),
            ('GET', '/registry/{name}/files.json', self.listing),
            ('GET', '/registry/{name}/{path:path}', self.file),
        ]
