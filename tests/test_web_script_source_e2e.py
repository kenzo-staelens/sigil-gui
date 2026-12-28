"""End to end: a yml sigil served by the real sigil-ui server, run through sigil's run_from_config.

Covers plain http and https (a stdlib TLS pipe in front of the server, trusted with a self-signed
cert from openssl via SSL_CERT_FILE). Skipped when openssl is not installed.

Run with:  python3 -B -m unittest discover -s tests -p 'test_web_script_source_e2e.py'
"""

import contextlib
import io
import os
import socket
import socketserver
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui.bootstrap import ensure_dependencies  # noqa: E402

ensure_dependencies()

from sigil import run_from_config  # noqa: E402
from sigil.models import ExitCodes  # noqa: E402

from sigil_ui.auth.access import AccessControl  # noqa: E402
from sigil_ui.auth.service import AuthService  # noqa: E402
from sigil_ui.client.web_source import WebScriptSource, WebSource  # noqa: E402
from sigil_ui.config import Settings  # noqa: E402
from sigil_ui.repository import Repository  # noqa: E402
from sigil_ui.store.fs_store import FsStore  # noqa: E402
from sigil_ui.web.server import AppServer, build_router  # noqa: E402

SIGIL = {
    'manifest.yml': 'manifest_version: v2\nname: e2e\ndescription: ""\nversion: "1.0.0"\nauthor: ""\n'
    'license:\ninclude:\n  - yml/*.yml\ndepends: []\n',
    'yml/root.yml': 'root:\n  name: e2e\n  script: root\n  script_dir: scripts\n  args: []\n',
    'scripts/root.py': 'from . import helper\n\n\ndef run(namespace=None, context=None):\n'
    '    print(helper.VALUE)\n',
    'scripts/helper.py': "VALUE = 'helped over the wire'\n",
    'scripts/big.py': '#' * (1024 * 1024 + 1) + '\n',
}


class _TlsPipe(socketserver.BaseRequestHandler):
    """Terminates TLS and pipes one request/response to the plain-http backend (clients send Connection: close)."""

    def handle(self):
        try:
            client = self.server.context.wrap_socket(self.request, server_side=True)
        except ssl.SSLError:  # the client rejected our certificate; the test checks its side
            return
        with client:
            request = b''
            while b'\r\n\r\n' not in request:
                chunk = client.recv(4096)
                if not chunk:
                    return
                request += chunk
            with socket.create_connection(('127.0.0.1', self.server.backend_port)) as backend:
                backend.sendall(request)
                while chunk := backend.recv(65536):
                    client.sendall(chunk)


class _TlsFront(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, backend_port: int, certfile: str, keyfile: str):
        self.backend_port = backend_port
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(certfile, keyfile)
        super().__init__(('127.0.0.1', 0), _TlsPipe)


def _serve(server) -> threading.Thread:
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return thread


class WebScriptSourceE2ETest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        cls.data = base / 'data'
        FsStore(cls.data).write('e2e', SIGIL)
        auth = AuthService(None)
        router = build_router(Repository(FsStore(cls.data)), auth, AccessControl(None))
        cls.server = AppServer(Settings(host='127.0.0.1', port=0, data_dir=cls.data), router, auth)
        cls.server_thread = _serve(cls.server)
        cls.http_root = f'http://127.0.0.1:{cls.server.server_port}/registry/e2e'

        cls.cert, cls.key = base / 'cert.pem', base / 'key.pem'
        try:
            subprocess.run(
                [
                    'openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                    '-subj', '/CN=localhost', '-addext', 'subjectAltName=DNS:localhost,IP:127.0.0.1',
                    '-keyout', str(cls.key), '-out', str(cls.cert),
                ],
                check=True,
                capture_output=True,
            )
        except (OSError, subprocess.CalledProcessError) as e:
            cls.cert = None
            cls.openssl_error = e
        cls.registry = base / 'registry'  # sigil's Registry writes here instead of ~/.sigil

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def setUp(self):
        self.registry.unlink(missing_ok=True)  # sigil logs (not fails) when a registry key is already set
        self.env = mock.patch.dict(os.environ, {'SIGIL_REGISTRY_PATH': str(self.registry)})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        for name in [k for k in sys.modules if k.startswith('_sigil_web_')]:
            del sys.modules[name]

    def _run(self, root: str) -> str:
        out = io.StringIO()
        with mock.patch.object(sys, 'argv', ['main.py']), contextlib.redirect_stdout(out):
            run_from_config(root, WebSource, script_source=WebScriptSource)
        return out.getvalue()

    def test_yml_sigil_over_http_runs_scripts(self):
        self.assertEqual(self._run(self.http_root).strip(), 'helped over the wire')

    def test_oversize_script_refused_by_real_server(self):
        with self.assertRaises(ValueError):
            WebScriptSource().import_module(self.http_root, 'scripts', 'big')

    def test_yml_sigil_over_https_runs_scripts(self):
        if self.cert is None:
            self.skipTest(f'openssl unavailable: {self.openssl_error}')
        front = _TlsFront(self.server.server_port, str(self.cert), str(self.key))
        _serve(front)
        try:
            root = f'https://localhost:{front.server_address[1]}/registry/e2e'
            with mock.patch.dict(os.environ, {'SSL_CERT_FILE': str(self.cert)}):
                self.assertEqual(self._run(root).strip(), 'helped over the wire')
        finally:
            front.shutdown()
            front.server_close()

    def test_missing_manifest_exits_cleanly(self):
        with self.assertRaises(SystemExit) as ctx:
            WebSource().read_manifest(self.http_root, 'missing.yml')
        self.assertEqual(ctx.exception.code, ExitCodes.FILE_NOT_FOUND.value)

    def test_https_untrusted_cert_refused(self):
        if self.cert is None:
            self.skipTest(f'openssl unavailable: {self.openssl_error}')
        front = _TlsFront(self.server.server_port, str(self.cert), str(self.key))
        _serve(front)
        try:
            root = f'https://localhost:{front.server_address[1]}/registry/e2e'
            with mock.patch.dict(os.environ, {'SSL_CERT_FILE': str(self.tmp.name) + '/none.pem'}):
                with self.assertRaises(urllib.error.URLError) as ctx:
                    self._run(root)
            self.assertIsInstance(ctx.exception.reason, ssl.SSLCertVerificationError)
        finally:
            front.shutdown()
            front.server_close()


if __name__ == '__main__':
    unittest.main()
