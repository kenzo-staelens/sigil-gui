import io
import logging
import shutil
from dataclasses import replace
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit

from sigil_ui.auth.access import AccessControl
from sigil_ui.auth.service import AuthService
from sigil_ui.auth.store import AuthStore
from sigil_ui.config import Settings
from sigil_ui.errors import AppError, not_found, too_large
from sigil_ui.repository import Repository
from sigil_ui.store.fs_store import FsStore

from .handlers.account_handlers import AccountHandlers
from .handlers.admin_handlers import AdminHandlers
from .handlers.avatar_handlers import AvatarHandlers
from .handlers.auth_handlers import AuthHandlers
from .handlers.code_handlers import CodeHandlers
from .handlers.collection_handlers import CollectionHandlers
from .handlers.issue_handlers import IssueHandlers, LabelHandlers
from .handlers.notification_handlers import NotificationHandlers
from .handlers.registry_handlers import RegistryHandlers
from .handlers.schema_handlers import SchemaHandlers
from .handlers.team_handlers import TeamHandlers
from .handlers.sigil_handlers import SigilHandlers
from .http import Request, Response, json_response
from .router import Router
from .static import serve_static

_logger = logging.getLogger(__name__)
MAX_BODY_BYTES = 30 * 1024 * 1024
WRITE_METHODS = {'POST', 'PUT', 'PATCH', 'DELETE'}


def build_router(repository: Repository, auth: AuthService, access: AccessControl) -> Router:
    router = Router()
    for handlers in (
        SchemaHandlers(),
        CodeHandlers(),
        AuthHandlers(auth, access),
        AccountHandlers(auth, repository),
        AvatarHandlers(auth),
        AdminHandlers(auth, access),
        TeamHandlers(auth, access),
        SigilHandlers(repository, access),
        CollectionHandlers(repository, access),
        IssueHandlers(access, repository),
        LabelHandlers(access, repository),
        NotificationHandlers(access),
        RegistryHandlers(repository, access),
    ):
        router.add_all(handlers.routes())
    return router


class AppServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, settings: Settings, router: Router, auth: AuthService):
        super().__init__((settings.host, settings.port), RequestHandler)
        self.settings = settings
        self.router = router
        self.auth = auth


class RequestHandler(BaseHTTPRequestHandler):
    server: AppServer

    def _request(self) -> Request:
        parts = urlsplit(self.path)
        length = int(self.headers.get('Content-Length') or 0)
        if length > MAX_BODY_BYTES:
            raise too_large('request body too large')
        return Request(
            method=self.command,
            path=parts.path,
            query=dict(parse_qsl(parts.query)),
            body=self.rfile.read(length) if length else b'',
            cookies={k: m.value for k, m in SimpleCookie(self.headers.get('Cookie', '')).items()},
            secure=self.headers.get('X-Forwarded-Proto') == 'https',
            user_agent=self.headers.get('User-Agent', ''),
        )

    def _dispatch(self, request: Request) -> Response:
        if resolved := self.server.router.resolve(request):
            handler, routed = resolved
            return handler(routed)
        if request.method == 'GET' and not request.path.startswith(('/api', '/registry')):
            return serve_static(self.server.settings.static_dir, request.path)
        raise not_found(f'{request.method} {request.path}')

    def _handle(self) -> None:
        try:
            request = self._request()
            principal = self.server.auth.identify(request.method, self.headers, request.cookies, request.query)
            response = self._dispatch(replace(request, principal=principal))
            if request.method in WRITE_METHODS:
                _logger.info('%s %s -> %s', request.method, request.path, response.status)
        except AppError as e:
            response = json_response({'error': e.message}, e.status)
            if e.status == 401 and self.path.startswith('/registry'):
                response.headers['WWW-Authenticate'] = 'Basic realm="sigil-ui"'  # lets sigil clients send credentials
        except Exception:
            _logger.exception('unhandled error for %s %s', self.command, self.path)
            response = json_response({'error': 'internal server error'}, 500)
        self._send(response)

    def _send(self, response: Response) -> None:
        spool = response.file
        try:
            length = len(response.body) if spool is None else spool.seek(0, io.SEEK_END)
            if spool is not None:
                spool.seek(0)
            self.send_response(response.status)
            self.send_header('Content-Type', response.content_type)
            self.send_header('Content-Length', str(length))
            for key, value in response.headers.items():
                self.send_header(key, value)
            self.end_headers()
            if self.command != 'HEAD':
                if spool is None:
                    self.wfile.write(response.body)
                else:
                    shutil.copyfileobj(spool, self.wfile)
        finally:
            if spool is not None:
                spool.close()

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _handle

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        _logger.debug(format, *args)


def serve(settings: Settings) -> None:
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    store = FsStore(settings.data_dir)  # also creates the data directory
    auth = AuthService(AuthStore(settings.data_dir / '.auth.sqlite') if settings.accounts else None, settings.registration)
    if auth.store:
        auth.bootstrap_admin(settings.admin)
        auth.store.migrate_collections_json(settings.data_dir / '.collections.json')
    router = build_router(Repository(store), auth, AccessControl(auth.store))
    server = AppServer(settings, router, auth)
    _logger.info('sigil-ui on http://%s:%s  (data: %s)', *server.server_address[:2], settings.data_dir)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        _logger.info('shutting down')
    finally:
        server.server_close()
