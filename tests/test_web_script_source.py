"""Run with:  python3 -B -m unittest tests.test_web_script_source"""

import functools
import importlib.util
import io
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import zipfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import ModuleType
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui.bootstrap import ensure_dependencies  # noqa: E402

ensure_dependencies()

from sigil_ui.client import web_source  # noqa: E402
from sigil_ui.client.web_source import WebScriptSource, WebSource  # noqa: E402
from sigil_ui.store.web_export import web_export  # noqa: E402


class _Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if '/redirect/' in self.path:  # cross-origin: same host, other name = other origin
            self.send_response(302)
            self.send_header('Location', f'http://localhost:{self.server.server_port}/demo/scripts/tool.py')
            self.end_headers()
        else:
            super().do_GET()

    def log_message(self, *args):
        pass


class WebScriptSourceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        (base / 'demo' / 'scripts').mkdir(parents=True)
        (base / 'demo' / 'scripts' / 'tool.py').write_text(
            'from . import helper\n\ndef run(namespace=None, context=None):\n    return helper.VALUE\n'
        )
        (base / 'demo' / 'scripts' / 'helper.py').write_text("VALUE = 'helped'\n")
        (base / 'demo' / 'scripts' / 'big.py').write_bytes(b'#' * (1024 * 1024 + 1))
        (base / 'base' / 'scripts').mkdir(parents=True)
        (base / 'base' / 'scripts' / 'inherited.py').write_text(
            "def run(namespace=None, context=None):\n    return 'inherited'\n"
        )
        (base / 'x' / 'demo' / 'scripts').mkdir(parents=True)
        (base / 'x' / 'demo' / 'scripts' / 'tool.py').write_text(
            'from . import helper\n\ndef run(namespace=None, context=None):\n    return helper.VALUE\n'
        )
        (base / 'x' / 'demo' / 'scripts' / 'helper.py').write_text("VALUE = 'other'\n")
        (base / 'json' / 'scripts').mkdir(parents=True)
        (base / 'json' / 'scripts' / 'tool.py').write_text(
            "def run(namespace=None, context=None):\n    return 'json-root'\n"
        )
        cls.server = ThreadingHTTPServer(
            ('127.0.0.1', 0), functools.partial(_Handler, directory=cls.tmp.name)
        )
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.root = f'http://127.0.0.1:{cls.server.server_port}/demo'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def setUp(self):
        self.source = WebScriptSource()

    def tearDown(self):
        for name in [k for k in sys.modules if k.startswith('_sigil_web_')]:
            del sys.modules[name]

    def test_loads_module_and_relative_helper(self):
        module = self.source.import_module(self.root, 'scripts', 'tool')
        self.assertEqual(module.run(), 'helped')

    def test_dotdot_absolute_and_backslash_rejected(self):
        for path in ('../demo', '/demo', 'scripts\\x', 'scripts/./x'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.source.import_module(self.root, path, 'tool')

    def test_bad_module_name_rejected(self):
        for name in ('a.b', 'a/b', ''):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.source.import_module(self.root, 'scripts', name)

    def test_cross_origin_redirect_refused(self):
        with self.assertRaises(urllib.error.URLError):
            self.source.import_module(self.root, 'redirect', 'tool')

    def test_allowed_host_keeps_root_port(self):
        with mock.patch.dict(os.environ, {web_source.ALLOW_ENV: 'localhost'}):
            module = self.source.import_module(self.root, 'redirect', 'tool')
        self.assertTrue(callable(module.run))

    def test_oversize_file_refused(self):
        with self.assertRaises(ValueError):
            self.source.import_module(self.root, 'scripts', 'big')

    def test_missing_file_is_file_not_found(self):
        with self.assertRaises(FileNotFoundError):
            self.source.import_module(self.root, 'scripts', 'missing')

    def test_no_path_returns_none(self):
        self.assertIsNone(self.source.import_module(self.root, None, 'tool'))

    def test_other_sigil_on_same_origin_allowed(self):
        other = f'{self.root.rsplit("/", 1)[0]}/base'
        module = self.source.import_module(other, 'scripts', 'inherited')
        self.assertEqual(module.run(), 'inherited')

    def test_root_named_like_stdlib_does_not_replace_it(self):
        real_json = sys.modules['json']
        module = self.source.import_module(f'{self.root.rsplit("/", 1)[0]}/json', 'scripts', 'tool')
        self.assertEqual(module.run(), 'json-root')
        self.assertIs(sys.modules['json'], real_json)

    def test_empty_path_root_does_not_replace_sigil(self):
        before = sys.modules.get('sigil')
        self.source.import_module(f'http://127.0.0.1:{self.server.server_port}', 'demo/scripts', 'tool')
        self.assertIs(sys.modules.get('sigil'), before)

    def test_roots_with_same_last_segment_do_not_collide(self):
        first = self.source.import_module(self.root, 'scripts', 'tool')
        other = f'{self.root.rsplit("/", 1)[0]}/x/demo'
        second = self.source.import_module(other, 'scripts', 'tool')
        self.assertEqual(first.run(), 'helped')
        self.assertEqual(second.run(), 'other')

    def test_query_token_kept_on_every_url(self):
        self.assertEqual(
            web_source._join('http://h/x?token=t', 'scripts', 'a.py'),
            'http://h/x/scripts/a.py?token=t',
        )

    def test_web_source_token_after_filename(self):
        with mock.patch.object(web_source, '_get', return_value='{}') as get:
            WebSource().read('http://h/x?token=t', 'manifest.json')
        get.assert_called_once_with('http://h/x?token=t', 'http://h/x/manifest.json?token=t')

    def test_web_export_entrypoint_uses_script_source(self):
        with zipfile.ZipFile(io.BytesIO(web_export('demo', 'http://127.0.0.1:8000'))) as archive:
            main = archive.read('main.py').decode()
            source = archive.read('web_source.py').decode()
        compile(main, 'main.py', 'exec')
        compile(source, 'web_source.py', 'exec')
        self.assertIn('script_source=WebScriptSource', main)
        self.assertIn('class WebScriptSource', source)

    def test_script_source_import_fallback(self):
        path = Path(web_source.__file__)
        with mock.patch.dict(sys.modules, {'sigil': ModuleType('sigil')}):
            spec = importlib.util.spec_from_file_location('web_source_fallback', path)
            fallback = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(fallback)
        self.assertIs(fallback.ScriptSource, object)


if __name__ == '__main__':
    unittest.main()
