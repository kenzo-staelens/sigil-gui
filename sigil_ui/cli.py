"""Run the sigil repository UI:  sigil-ui [--host H] [--port P] [--data DIR]
(or python3 -m sigil_ui, or python3 main.py from the repo)
Reset a locked-out admin without the server:  sigil-ui --accounts --reset-admin USERNAME
"""

import secrets
import sys

from sigil_ui.auth.passwords import hash_password
from sigil_ui.auth.store import AuthStore
from sigil_ui.bootstrap import ensure_dependencies
from sigil_ui.config import Settings


def reset_admin(settings: Settings) -> int:
    """New random password for an existing admin, printed once. Its sessions and access tokens end. Returns the exit code."""
    name = settings.reset_admin
    db_path = settings.data_dir / '.auth.sqlite'
    if not settings.accounts:
        print('error: accounts are off, so there are no admins to reset (add --accounts)', file=sys.stderr)
        return 1
    if not db_path.is_file():  # AuthStore would create an empty database here
        print(f'error: no accounts database at {db_path}', file=sys.stderr)
        return 1
    store = AuthStore(db_path)
    user = store.user(name)
    if user is None:
        print(f'error: no user {name!r}', file=sys.stderr)
        return 1
    if user.role != 'admin':
        print(f'error: {name!r} is not an admin', file=sys.stderr)
        return 1
    password = secrets.token_urlsafe(12)
    store.update_user(name, password_hash=hash_password(password))  # also ends sessions and deletes access tokens
    print(f'new password for {name}: {password}')
    return 0


def main(argv: list[str] | None = None) -> int:
    settings = Settings.from_args(argv)
    if settings.reset_admin:
        return reset_admin(settings)  # no server, no sigil/pyyaml needed
    ensure_dependencies()
    # imported late: these need sigil/pyyaml, which may only exist after bootstrap
    from sigil_ui.web.server import serve

    serve(settings)
    return 0
