"""Sigil ``DataSource`` and ``ScriptSource`` that read a sigil from a sigil-ui repository over HTTP.

Self-contained on purpose (only sigil + the standard library, plus pyyaml when
available), so it can be copied into another project as is::

    from web_source import WebSource, WebScriptSource
    from sigil import Parser

    parser = Parser(WebSource)
    manifest = parser.get_manifest('http://host:8000/registry/mycli', 'manifest.yml')
    config = parser.load('http://host:8000/registry/mycli', manifest)

``root_path`` is the sigil's base url. ``WebScriptSource`` fetches scripts and *executes* them:
remote code execution by design, so only point it at a sigil you trust. Every fetch stays on the
root's origin (scheme, host, port); ``SIGIL_WEB_ALLOW=host1,host2`` adds hosts (their scheme and
port follow the root's), and redirects off the origin are refused. Only http/https, at most 1 MiB
per file, and no credentials are sent. A ``?token=`` in the root is kept on every script url.
"""

import fnmatch
import hashlib
import importlib.util
import json
import logging
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path, PurePosixPath
from types import ModuleType
from typing import Any
from urllib.parse import urlsplit

from sigil.datasource import DataSource
from sigil.models import ExitCodes

try:
    from sigil import ScriptSource
except ImportError:  # sigil without the ScriptSource export
    ScriptSource = object

try:
    import yaml
except ImportError:  # JSON-only sigils still work
    yaml = None

_logger = logging.getLogger(__name__)
TIMEOUT_SECONDS = 10
MAX_BYTES = 1024 * 1024
ALLOW_ENV = 'SIGIL_WEB_ALLOW'
_DEFAULT_PORT = {'http': 80, 'https': 443}
_LOOPBACK = ('localhost', '127.0.0.1', '::1')


def _glob_matches(pattern: str, path: str) -> bool:
    pattern_parts, path_parts = pattern.split('/'), path.split('/')
    return len(pattern_parts) == len(path_parts) and all(
        fnmatch.fnmatchcase(p, g) for g, p in zip(pattern_parts, path_parts)
    )


def _origin(url: str) -> tuple:
    parts = urlsplit(url)
    return parts.scheme, parts.hostname or '', parts.port or _DEFAULT_PORT.get(parts.scheme)


def _allowed_origins(root: str) -> set:
    root_origin = _origin(root)
    scheme, _, port = root_origin  # an allowed host follows the root's scheme and port
    extra = (host.strip().lower() for host in os.environ.get(ALLOW_ENV, '').split(','))
    return {root_origin, *((scheme, host, port) for host in extra if host)}


def _join(root: str, *parts: str) -> str:
    # a ?query on the root (e.g. ?token=) goes after the path, on every url
    base, sep, query = root.partition('?')
    segments = [base.rstrip('/'), *(p.strip('/') for p in parts if p.strip('/'))]
    return '/'.join(segments) + sep + query


def _package_name(root: str) -> str:
    # unique per root: can't replace a real module (sigil, json) nor collide with another root's package
    digest = hashlib.sha256(root.encode()).hexdigest()[:10]
    segment = re.sub(r'\W', '_', PurePosixPath(urlsplit(root).path).name) or 'sigil'
    return f'_sigil_web_{digest}_{segment}'


class _SameOriginRedirects(urllib.request.HTTPRedirectHandler):
    def __init__(self, allowed: set):
        self.allowed = allowed

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if _origin(newurl) not in self.allowed:
            raise urllib.error.URLError(f'refused redirect to {newurl}')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _get(root: str, url: str) -> str:
    parts = urlsplit(url)
    allowed = _allowed_origins(root)
    if parts.scheme not in _DEFAULT_PORT:
        raise ValueError(f'{url}: only http and https urls are fetched')
    if _origin(url) not in allowed:
        raise ValueError(f'{url} is off the sigil origin (add its host to {ALLOW_ENV} to allow it)')
    if parts.scheme == 'http' and parts.hostname not in _LOOPBACK:
        _logger.warning('fetching %s over plain http', url)
    opener = urllib.request.build_opener(_SameOriginRedirects(allowed))
    try:
        with opener.open(url, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
            body = response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise FileNotFoundError(url) from e
        e.close()
        raise
    if len(body) > MAX_BYTES:
        raise ValueError(f'{url} is larger than 1 MiB')
    return body.decode('utf-8')


class WebSource(DataSource):
    def _fetch(self, root_path: Path | str, filename: str) -> str:
        url = filename if filename.startswith(('http://', 'https://')) else _join(str(root_path), filename)
        return _get(str(root_path), url)

    def read(self, root_path: Path | str, filename: str) -> Any:
        try:
            text = self._fetch(root_path, filename)
        except FileNotFoundError:  # as JSONSource: a missing file exits cleanly, read_configuration maps it to None
            _logger.error("file '%s/%s' not found", root_path, filename)
            sys.exit(ExitCodes.FILE_NOT_FOUND.value)
        if filename.endswith('.json') or yaml is None:
            return json.loads(text)
        return yaml.safe_load(text)

    def read_configuration(self, root_path: Path | str, target: str) -> dict | None:
        try:
            return self.read(root_path, target)
        except SystemExit:  # read already logged it
            return None
        except (urllib.error.URLError, ValueError, OSError) as e:
            _logger.error('failed to load %s/%s\n  %s', root_path, target, e)
            return None

    def read_includes(self, root_path: Path | str, manifest: dict) -> list:
        available = json.loads(self._fetch(root_path, 'files.json'))
        return [
            _join(str(root_path), path)  # a full url: sigil hands it straight to read_configuration
            for pattern in manifest.get('include') or []
            for path in available
            if _glob_matches(str(pattern), path)
        ]


def _exec(root: str, url: str, module: ModuleType) -> None:
    exec(compile(_get(root, url), url, 'exec'), module.__dict__)


class _ScriptFinder:
    """Imports `<sigil>.<dir>.<name>` as `<root>/<dir>/<name>.py` for the packages import_module registered."""

    def __init__(self):
        self.packages: dict[str, tuple[str, tuple[str, ...]]] = {}  # package -> (root url, dir parts)

    def find_spec(self, fullname, path, target=None):
        if fullname.rpartition('.')[0] not in self.packages:
            return None
        return importlib.util.spec_from_loader(fullname, self)

    def create_module(self, spec):
        return None  # the default module

    def exec_module(self, module):
        package, _, leaf = module.__name__.rpartition('.')
        root, dirs = self.packages[package]
        _exec(root, _join(root, *dirs, f'{leaf}.py'), module)


_FINDER = _ScriptFinder()


class WebScriptSource(ScriptSource):
    def import_module(self, config_root, path: str | None, module_name: str) -> ModuleType | None:
        if path is None:
            _logger.warning('no root path declared for script loading, skipping %s', module_name)
            return None
        if (
            path.startswith('/')
            or '\\' in path
            or any(part in ('.', '..') for part in path.split('/'))
            or not module_name
            or any(c in module_name for c in '/\\.')
        ):
            raise ValueError(f'invalid script location {path!r} / {module_name!r}')

        root = str(config_root)
        dirs = [part for part in path.split('/') if part]
        name = _package_name(root)
        if _FINDER not in sys.meta_path:
            sys.meta_path.insert(0, _FINDER)
        for depth in range(len(dirs) + 1):  # parent packages, root first, so relative imports resolve
            package = '.'.join([name, *dirs[:depth]])
            _FINDER.packages[package] = (root, tuple(dirs[:depth]))
            fake = ModuleType(package)
            fake.__path__ = []
            sys.modules[package] = fake

        fullname = '.'.join([name, *dirs, module_name])
        module = ModuleType(fullname)
        module.__package__ = '.'.join([name, *dirs])
        sys.modules[fullname] = module
        _exec(root, _join(root, *dirs, f'{module_name}.py'), module)
        return module
