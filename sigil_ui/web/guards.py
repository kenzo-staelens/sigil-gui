"""Guards the handlers share: the account store that accounts-off must not reach, and the session-cookie-only rule."""

from sigil_ui.auth.access import AccessControl
from sigil_ui.auth.service import AuthService
from sigil_ui.auth.store import AuthStore
from sigil_ui.errors import invalid, not_found, unauthorized
from sigil_ui.web.http import Request, Response
from sigil_ui.web.router import Handler


def require_store(access: AccessControl | AuthService, feature: str | None = None) -> AuthStore:
    """The account store. Accounts off: 404 ``<feature> not found``, or 422 sign-in message when no feature is given."""
    if access.store is None:
        raise not_found(feature) if feature else invalid('sign-in is not enabled on this server')
    return access.store


def session_only(handler: Handler) -> Handler:
    """A session cookie is the one rule for account and notification routes: basic auth and access tokens are not enough."""
    def run(request: Request) -> Response:
        if request.principal.session is None:
            raise unauthorized()
        return handler(request)
    return run
