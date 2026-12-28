"""Export for web: a tiny project that runs a sigil straight from a sigil-ui server instead of from disk."""

import io
import re
import zipfile
from importlib.resources import files
from urllib.parse import quote

from sigil_ui.errors import invalid

ENTRYPOINT = """#!/usr/bin/env python3
# PYTHON_ARGCOMPLETE_OK
# Runs the sigil straight from the repository server; nothing but this file and web_source.py is needed.
# The sigil must be public (no credentials are sent). Its scripts are downloaded and executed: only run
# sigils from servers you trust. Needs a sigil version that can load scripts from a url root (1.8+).
from sigil import run_from_config
from web_source import WebSource, WebScriptSource

if __name__ == '__main__':
    run_from_config({url!r}, WebSource, script_source=WebScriptSource)
"""


def web_export(name: str, base_url: str) -> bytes:
    if not re.fullmatch(r'https?://[\w.\-:\[\]]+(/[\w.\-/~%]*)?', base_url):
        raise invalid('"base" must be the server address, e.g. https://sigils.example.com')
    url = f'{base_url.rstrip("/")}/registry/{quote(name)}'
    source = files('sigil_ui.client').joinpath('web_source.py').read_text(encoding='utf-8')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('main.py', ENTRYPOINT.format(url=url))
        archive.writestr('web_source.py', source)
    return buffer.getvalue()
