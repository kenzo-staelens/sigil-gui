import argparse
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
# Source checkout (main.py beside the package): data and config live there. Installed: in the working directory.
_BASE = PACKAGE_DIR.parent if (PACKAGE_DIR.parent / 'main.py').is_file() else Path.cwd()
DEFAULT_DATA_DIR = _BASE / 'data'
DEFAULT_CONFIG = _BASE / 'sigil-ui.toml'


def _load_file(path: Path, required: bool) -> dict:
    """Keys: host, port, data, accounts, auth. A missing default file is fine; a missing --config is not."""
    if not path.is_file():
        if required:
            raise SystemExit(f'config file not found: {path}')
        return {}
    with path.open('rb') as handle:
        return tomllib.load(handle)


def _truthy(value) -> bool:
    return str(value).strip().lower() in {'1', 'true', 'yes', 'on'}


@dataclass(frozen=True)
class Settings:
    host: str
    port: int
    data_dir: Path
    accounts: bool = False  # sign-in, per-user sigils, sharing
    registration: bool = True  # may visitors create their own account
    admin: str | None = None  # 'user:password' of the first admin (only used while there are no accounts)
    reset_admin: str | None = None  # --reset-admin USER: a command, not a server start (see main.py)
    static_dir: Path = PACKAGE_DIR / 'static'

    @classmethod
    def from_args(cls, argv: list[str] | None = None) -> 'Settings':
        # precedence: command line > environment > config file > built-in default
        pre = argparse.ArgumentParser(add_help=False)
        pre.add_argument('--config', type=Path, default=os.getenv('SIGIL_UI_CONFIG'))
        known, _ = pre.parse_known_args(argv)
        conf = _load_file(known.config or DEFAULT_CONFIG, required=bool(known.config))

        def setting(key: str, default):
            return os.getenv(f'SIGIL_UI_{key.upper()}', conf.get(key, default))

        parser = argparse.ArgumentParser(prog='sigil-ui', description='sigil repository manager')
        parser.add_argument(
            '--config', type=Path, help=f'TOML file with host/port/data/accounts/auth (default {DEFAULT_CONFIG.name}; also SIGIL_UI_CONFIG)'
        )
        parser.add_argument(
            '--host',
            default=setting('host', '127.0.0.1'),
            help='bind address (use --accounts before anything but 127.0.0.1)',
        )
        parser.add_argument('--port', type=int, default=int(setting('port', 8000)))
        parser.add_argument(
            '--data',
            type=Path,
            default=Path(setting('data', DEFAULT_DATA_DIR)),
            help='directory holding the repository (one folder per sigil)',
        )
        parser.add_argument(
            '--accounts',
            action='store_true',
            default=_truthy(setting('accounts', False)),
            help='require sign-in; sigils get owners, sharing and teams (also SIGIL_UI_ACCOUNTS=1)',
        )
        parser.add_argument(
            '--auth',
            default=setting('auth', None),
            metavar='USER:PASSWORD',
            help='implies --accounts; creates this admin if there are no accounts yet (also SIGIL_UI_AUTH)',
        )
        parser.add_argument(
            '--registration',
            action=argparse.BooleanOptionalAction,
            default=_truthy(setting('registration', True)),
            help='let visitors create their own account (default on; also SIGIL_UI_REGISTRATION=0)',
        )
        parser.add_argument(
            '--reset-admin',
            metavar='USERNAME',
            help='set a new random password for this admin, print it once, end its sessions and tokens, and exit',
        )
        args = parser.parse_args(argv)
        if args.auth and ':' not in args.auth:
            parser.error('--auth must look like USER:PASSWORD')
        return cls(host=args.host, port=args.port, data_dir=args.data.resolve(),
                   accounts=args.accounts or bool(args.auth), registration=args.registration, admin=args.auth,
                   reset_admin=args.reset_admin)
