"""Notifications of the signed-in user: /api/notifications*. Session cookie only, like /api/account.

Notifications are written by issue_handlers. Only sigils the user can still view are listed or counted.
With accounts off every route answers 404.
"""

from sigil_ui.auth import policy
from sigil_ui.auth.access import AccessControl
from sigil_ui.auth.models import SigilMeta
from sigil_ui.auth.store import AuthStore
from sigil_ui.errors import invalid, not_found, unauthorized
from sigil_ui.web.handlers.sigil_handlers import DEFAULT_PER_PAGE, MAX_PER_PAGE, _int
from sigil_ui.web.http import Request, Response, json_response
from sigil_ui.web.router import Handler


class NotificationHandlers:
    def __init__(self, access: AccessControl):
        self.access = access

    @property
    def store(self) -> AuthStore:
        if self.access.store is None:
            raise not_found('notifications')
        return self.access.store

    def _run_guarded(self, handler: Handler, request: Request) -> Response:
        _ = self.store
        if request.principal.session is None:  # access tokens and basic auth are not enough here
            raise unauthorized()
        return handler(request)

    def _guard(self, handler: Handler) -> Handler:
        return lambda request: self._run_guarded(handler, request)

    def _visible(self, request: Request) -> list[str]:
        who = request.principal
        metas = self.store.all_meta()
        return [s for s in self.store.notified_sigils(who.name)
                if policy.can_view(who, metas.get(s) or SigilMeta.unmanaged(s))]

    def list(self, request: Request) -> Response:
        q = request.query
        who = request.principal
        visible = self._visible(request)
        found = self.store.notification_page(
            who.name, visible, q.get('unread', '') in ('1', 'true'),
            max(_int(q.get('page'), 1), 1), min(max(_int(q.get('per_page'), DEFAULT_PER_PAGE), 1), MAX_PER_PAGE))
        return json_response({**found, 'unread': self.store.unread_count(who.name, visible)})

    def count(self, request: Request) -> Response:
        return json_response({'unread': self.store.unread_count(request.principal.name, self._visible(request))})

    def mark_read(self, request: Request) -> Response:
        who = request.principal
        body = request.json()
        if not isinstance(body, dict):
            raise invalid('send {"ids": [numbers]} or {"all": true}')
        if body.get('all') is True:
            self.store.mark_read(who.name, None)
        else:
            ids = body.get('ids')
            if not isinstance(ids, list) or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
                raise invalid('send {"ids": [numbers]} or {"all": true}')
            self.store.mark_read(who.name, ids)
        return json_response({'ok': True, 'unread': self.store.unread_count(who.name, self._visible(request))})

    def routes(self) -> list:
        return [(method, path, self._guard(handler)) for method, path, handler in (
            ('GET', '/api/notifications', self.list),
            ('GET', '/api/notifications/count', self.count),
            ('POST', '/api/notifications/read', self.mark_read),
        )]
