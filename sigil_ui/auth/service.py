"""Identity: who is making a request (session cookie, basic auth, link tokens) and account management."""

import base64
import logging
import re
import time
from collections.abc import Mapping

from sigil_ui.errors import AppError, bad_request, conflict, forbidden, invalid, not_found, too_many, unauthorized

from .access import AccessControl
from .account_store import TOKEN_PREFIX, iso, session_ref
from .models import LOCAL, Principal, User
from .preferences import merged
from .passwords import DUMMY_HASH, MIN_LENGTH, hash_password, verify_password
from .store import AuthStore

_logger = logging.getLogger(__name__)
SESSION_COOKIE = 'sigil_session'
LINKS_COOKIE = 'sigil_links'
SESSION_TTL = 14 * 24 * 3600
RESET_TTL = 24 * 3600
MAX_LINK_TOKENS = 20
MAX_FAILURES, FAILURE_WINDOW = 10, 300
SAFE_METHODS = frozenset({'GET', 'HEAD'})  # the only methods an access token may be used for
MAX_TOKEN_NAME = 60
USERNAME_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.@-]{0,63}$')


def check_username(name: str) -> str:
    if not USERNAME_RE.match(name):
        raise invalid('username: use letters, digits, "_", "-", "." or "@" (max 64)')
    return name


def check_password(password: str) -> str:
    if len(password) < MIN_LENGTH:
        raise invalid(f'password must be at least {MIN_LENGTH} characters')
    return password


class AuthService:
    """``store=None`` means authentication is off and everyone is the local admin."""

    def __init__(self, store: AuthStore | None, registration: bool = True):
        self.store = store
        self.registration = registration  # may anyone create an account?
        self._failures: dict[str, list[float]] = {}

    @property
    def enabled(self) -> bool:
        return self.store is not None

    # -- identifying requests ----------------------------------------------
    def identify(self, method: str, headers: Mapping[str, str], cookies: Mapping[str, str], query: Mapping[str, str]) -> Principal:
        if self.store is None:
            return LOCAL
        links = [t for t in cookies.get(LINKS_COOKIE, '').split(',') + [query.get('token', '')] if t]
        user, session = None, None
        if token := cookies.get(SESSION_COOKIE):
            user = self.store.session_user(token)
            session = session_ref(token) if user else None
        if user is None and (basic := headers.get('Authorization', '')).lower().startswith('basic '):
            user = self._basic(basic[6:], method)
        if user is None:
            return Principal(link_tokens=frozenset(links[:MAX_LINK_TOKENS]))
        roles = self.store.team_roles_of(user.name)
        return Principal(user.name, user.role, frozenset(roles), frozenset(links[:MAX_LINK_TOKENS]), session, roles)

    def _basic(self, encoded: str, method: str) -> User:
        assert self.store is not None
        try:
            name, _, password = base64.b64decode(encoded).decode().partition(':')
        except ValueError as e:
            raise unauthorized('malformed credentials') from e
        if method in SAFE_METHODS and password.startswith(TOKEN_PREFIX) and (found := self.store.token_user(password)):
            return User(*found)
        # a wrong or unsafe-method token ends up here as a wrong password: it counts toward the login throttle
        return self._check_credentials(name, password)

    # -- login ---------------------------------------------------------------
    def _check_credentials(self, name: str, password: str) -> User:
        assert self.store is not None
        recent = [t for t in self._failures.get(name, []) if t > time.time() - FAILURE_WINDOW]
        if len(recent) >= MAX_FAILURES:
            raise too_many('too many failed attempts, try again in a few minutes')
        found = self.store.password_hash(name)
        valid = verify_password(password, found[1] if found else DUMMY_HASH)
        if not (found and valid and not found[0].disabled):
            self._failures[name] = [*recent, time.time()]
            _logger.warning('failed login for %r', name)
            raise unauthorized('wrong username or password')
        self._failures.pop(name, None)
        return found[0]

    def login(self, name: str, password: str, user_agent: str = '') -> str:
        assert self.store is not None
        user = self._check_credentials(name, password)
        _logger.info('%s signed in', user.name)
        return self.store.create_session(user.name, SESSION_TTL, user_agent)

    def logout(self, token: str | None) -> None:
        if self.store and token:
            self.store.delete_session(token)

    # -- accounts --------------------------------------------------------------
    def create_user(self, name: str, password: str, role: str = 'user') -> None:
        assert self.store is not None
        self.store.add_user(check_username(name), hash_password(check_password(password)), role)
        _logger.info('created %s account %s', role, name)

    def register(self, name: str, password: str, user_agent: str = '') -> str:
        """Self-service sign-up; always a plain 'user'. Returns a session token."""
        if not self.registration:
            raise forbidden('registration is closed: ask an administrator for an account')
        self.create_user(name, password)
        return self.login(name, password, user_agent)

    def set_password(self, name: str, password: str, keep_session: str | None = None) -> None:
        assert self.store is not None
        self.store.update_user(name, password_hash=hash_password(check_password(password)), keep_session=keep_session)

    def change_own_password(self, name: str, current: str, new: str, keep_session: str | None = None) -> None:
        """Every other session of the account ends; ``keep_session`` (the caller's own) stays."""
        self._check_credentials(name, current)
        self.set_password(name, new, keep_session)

    def delete_own_account(self, name: str, password: str) -> None:
        """Sessions, tokens and preferences go; sigils stay (``store.delete_user``). Team owners and the last admin must act first."""
        assert self.store is not None
        self._check_credentials(name, password)
        self.store.delete_user(name, keep_an_admin=True)  # the last-admin 409 is raised inside its transaction
        _logger.info('%s deleted their account', name)

    # -- password reset links ---------------------------------------------------------
    def issue_reset(self, admin: str, name: str) -> dict:
        """A one-time link for ``name``. The secret is returned once; only its hash is stored."""
        assert self.store is not None
        found = self.store.user(name)
        if found is None:
            raise not_found(f'user {name!r}')
        if found.disabled:
            raise conflict(f'{name!r} is disabled: enable the account before issuing a reset link')
        secret, expires = self.store.issue_reset(name, admin, RESET_TTL)
        _logger.info('%s issued a password reset link for %s', admin, name)
        return {'token': secret, 'expires_at': iso(expires), 'path': f'/#/reset?token={secret}'}

    def redeem_reset(self, token: str, password: str) -> str:
        """Sets the password from a reset link and ends the account's sessions and tokens. Returns the username. Does not sign in."""
        assert self.store is not None
        if self.store.peek_reset(token) is None:  # checked before the costly hash, so junk tokens cost nothing
            raise invalid('invalid or expired reset link')
        hashed = hash_password(check_password(password))  # a weak password is refused before the link is spent
        user = self.store.redeem_reset(token, hashed)  # the spend itself is atomic: a link used meanwhile still fails here
        if user is None:
            raise invalid('invalid or expired reset link')
        _logger.info('%s reset their password from a reset link', user)
        return user

    # -- account settings ----------------------------------------------------------
    def preferences(self, name: str) -> dict:
        """The full preferences of ``name`` with defaults filled in. Nothing is saved."""
        assert self.store is not None
        return merged(self.store.preferences(name), {})

    def update_preferences(self, name: str, update: object) -> dict:
        assert self.store is not None
        values = merged(self.store.preferences(name), update, usable=lambda cid: self._may_use_collection(name, cid))
        self.store.save_preferences(name, values)
        return values

    def _may_use_collection(self, name: str, collection_id: int) -> bool:
        """Same rule as the collection routes: the collection must be viewable and the account may put sigils in it."""
        assert self.store is not None
        user = self.store.user(name)
        roles = self.store.team_roles_of(name)
        who = Principal(name, user.role if user else 'user', frozenset(roles), team_roles=roles)
        try:
            AccessControl(self.store).usable_collection(who, collection_id)
        except AppError:  # not viewable (404) or not usable (403)
            return False
        return True

    def create_token(self, name: str, label: object, expires_days: object = None) -> dict:
        """A new personal access token (read only, see ``_basic``). The returned dict holds the secret once."""
        assert self.store is not None
        label = label.strip() if isinstance(label, str) else ''
        if not 1 <= len(label) <= MAX_TOKEN_NAME:
            raise bad_request(f'a token name is 1 to {MAX_TOKEN_NAME} characters')
        if expires_days is not None and (isinstance(expires_days, bool) or not isinstance(expires_days, int)
                                         or not 1 <= expires_days <= 365):
            raise bad_request('expires_days must be a whole number from 1 to 365')
        _logger.info('%s created access token %r', name, label)
        return self.store.add_token(name, label, expires_days)

    def bootstrap_admin(self, credentials: str | None) -> None:
        """First run: ``--auth user:password`` creates the initial admin if there are no accounts."""
        assert self.store is not None
        if self.store.user_count():
            return
        if not credentials:
            _logger.warning('no accounts yet: start once with --auth USER:PASSWORD to create the admin')
            return
        name, _, password = credentials.partition(':')
        self.create_user(name, password, 'admin')
