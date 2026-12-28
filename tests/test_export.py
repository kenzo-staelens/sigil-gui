"""Zip export into a shared archive, and streaming a spooled file body. Run with:  py -m unittest discover -s tests"""

import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui.store.archive import export_zip, export_zip_into  # noqa: E402
from sigil_ui.web.http import Response  # noqa: E402
from sigil_ui.web.server import RequestHandler  # noqa: E402

FILES = {'manifest.yaml': 'name: demo\n', 'scripts/run.py': 'print(1)\n'}


class ExportZipTests(unittest.TestCase):
    def test_export_zip_into_without_prefix_matches_export_zip_layout(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as archive:
            export_zip_into(archive, FILES)
        with zipfile.ZipFile(io.BytesIO(export_zip(FILES))) as old, zipfile.ZipFile(buffer) as new:
            self.assertEqual(sorted(old.namelist()), sorted(new.namelist()))
            for name in old.namelist():
                self.assertEqual(old.read(name), new.read(name))

    def test_export_zip_into_prefix_nests_every_file(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as archive:
            export_zip_into(archive, FILES, 'demo/')
        with zipfile.ZipFile(buffer) as archive:
            self.assertEqual(sorted(archive.namelist()), ['demo/manifest.yaml', 'demo/scripts/run.py'])


class SendFileBodyTests(unittest.TestCase):
    def _handler(self, command: str) -> tuple[RequestHandler, io.BytesIO]:
        handler = RequestHandler.__new__(RequestHandler)  # no socket: only the fields _send uses
        handler.command = command
        handler.wfile = io.BytesIO()
        handler.send_response = Mock()
        handler.send_header = Mock()
        handler.end_headers = Mock()
        return handler, handler.wfile

    def test_file_body_sends_its_size_streams_it_and_closes_the_file(self):
        with tempfile.TemporaryFile() as spool:
            spool.write(b'x' * 100_000)
            spool.seek(0)
            handler, wfile = self._handler('GET')
            handler._send(Response(200, file=spool, content_type='application/zip'))
            headers = {c.args[0]: c.args[1] for c in handler.send_header.call_args_list}
            self.assertEqual(headers['Content-Length'], '100000')
            self.assertEqual(wfile.getvalue(), b'x' * 100_000)
            self.assertTrue(spool.closed)

    def test_file_body_is_closed_on_head_too(self):
        spool = io.BytesIO(b'abc')
        handler, wfile = self._handler('HEAD')
        handler._send(Response(200, file=spool))
        self.assertEqual(wfile.getvalue(), b'')
        self.assertTrue(spool.closed)

    def test_plain_body_is_unchanged(self):
        handler, wfile = self._handler('GET')
        handler._send(Response(200, b'{}'))
        headers = {c.args[0]: c.args[1] for c in handler.send_header.call_args_list}
        self.assertEqual(headers['Content-Length'], '2')
        self.assertEqual(wfile.getvalue(), b'{}')


if __name__ == '__main__':
    unittest.main()
