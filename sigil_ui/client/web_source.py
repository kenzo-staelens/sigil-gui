"""A sigil ``DataSource`` that reads a sigil from a sigil-ui repository over HTTP.

Self-contained on purpose (only sigil + the standard library, plus pyyaml when
available), so it can be copied into another project as is::

    from web_source import WebSource
    from sigil import Parser

    parser = Parser(WebSource)
    manifest = parser.get_manifest('http://host:8000/registry/mycli', 'manifest.yml')
    config = parser.load('http://host:8000/registry/mycli', manifest)

``root_path`` is the sigil's base url. Scripts are *not* fetched: sigil's script
sources are separate from datasources, so scripts still come from disk.
"""

import fnmatch
import json
import logging
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from sigil.datasource import DataSource

try:
    import yaml
except ImportError:  # JSON-only sigils still work
    yaml = None

_logger = logging.getLogger(__name__)
TIMEOUT_SECONDS = 10


def _glob_matches(pattern: str, path: str) -> bool:
    pattern_parts, path_parts = pattern.split('/'), path.split('/')
    return len(pattern_parts) == len(path_parts) and all(
        fnmatch.fnmatchcase(p, g) for g, p in zip(pattern_parts, path_parts)
    )


class WebSource(DataSource):
    def _fetch(self, root_path: Path | str, filename: str) -> str:
        url = filename if filename.startswith(('http://', 'https://')) else f'{str(root_path).rstrip("/")}/{filename}'
        with urllib.request.urlopen(url, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
            return response.read().decode()

    def read(self, root_path: Path | str, filename: str) -> Any:
        text = self._fetch(root_path, filename)
        if filename.endswith('.json') or yaml is None:
            return json.loads(text)
        return yaml.safe_load(text)

    def read_configuration(self, root_path: Path | str, target: str) -> dict | None:
        try:
            return self.read(root_path, target)
        except (urllib.error.URLError, ValueError, OSError) as e:
            _logger.error('failed to load %s/%s\n  %s', root_path, target, e)
            return None

    def read_includes(self, root_path: Path | str, manifest: dict) -> list:
        available = json.loads(self._fetch(root_path, 'files.json'))
        base = str(root_path).rstrip('/')
        return [
            f'{base}/{path}'  # a full url: sigil hands it straight to read_configuration
            for pattern in manifest.get('include') or []
            for path in available
            if _glob_matches(str(pattern), path)
        ]
