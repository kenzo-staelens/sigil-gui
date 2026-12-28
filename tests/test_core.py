"""Run with:  py -m unittest discover -s tests   (needs sigil + pyyaml, see main.py)"""

import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui.bootstrap import ensure_dependencies  # noqa: E402

ensure_dependencies()

from sigil_ui.analysis.graph import find_cycle  # noqa: E402
from sigil_ui.errors import AppError  # noqa: E402
from sigil_ui.introspection.schema import build_schema  # noqa: E402
from sigil_ui.model.projection import files_to_view, view_to_files  # noqa: E402
from sigil_ui.repository import Repository  # noqa: E402
from sigil_ui.store.archive import import_zip  # noqa: E402
from sigil_ui.store.fs_store import FsStore  # noqa: E402
from sigil_ui.new_sigil import new_sigil_files  # noqa: E402


class ProjectionTest(unittest.TestCase):
    def test_roundtrip_keeps_unknown_properties_and_new_commands(self):
        files = new_sigil_files('demo')
        view = files_to_view(files)
        view['commands']['root']['def']['some_future_key'] = 1
        view['commands']['root_run'] = {'file': None, 'def': {'name': 'run', 'parent': 'root'}}
        again = files_to_view(view_to_files(view, files))
        self.assertEqual(again['commands']['root']['def']['some_future_key'], 1)
        self.assertEqual(again['commands']['root_run']['file'], 'yml/root_run.yml')
        self.assertIn('main.py', view_to_files(view, files))  # entrypoint untouched


class SchemaTest(unittest.TestCase):
    def test_fields_come_from_sigil_and_argparse(self):
        schema = build_schema()
        command = {f['key'] for f in schema['command']}
        argument = {f['key'] for f in schema['argument']}
        self.assertTrue({'name', 'script', 'inherit', 'epilog'} <= command)
        self.assertTrue({'action', 'nargs', 'choices', 'metavar'} <= argument)


class SafetyTest(unittest.TestCase):
    def test_cycle_detection(self):
        self.assertEqual(find_cycle({'a': ['b'], 'b': ['a']}), ['a', 'b', 'a'])
        self.assertIsNone(find_cycle({'a': ['b'], 'b': []}))

    def test_zip_slip_is_rejected(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as archive:
            archive.writestr('manifest.yml', 'name: x')
            archive.writestr('../evil.py', 'boom')
        with self.assertRaises(AppError):
            import_zip(buffer.getvalue())


class JsonSigilTest(unittest.TestCase):
    def test_json_manifest_roundtrips_as_json(self):
        files = {
            'manifest.json': json.dumps({'name': 'j', 'include': ['yml/*.json'], 'depends': []}),
            'yml/root.json': json.dumps({'root': {'name': 'j', 'args': []}}),
        }
        out = view_to_files(files_to_view(files), files)
        self.assertNotIn('manifest.yml', out)
        self.assertEqual(json.loads(out['yml/root.json'])['root']['name'], 'j')


class HelperScriptTest(unittest.TestCase):
    def test_marker_must_be_near_the_top(self):
        from sigil_ui.model.scripts import is_helper
        self.assertTrue(is_helper('# sigil-ui: helper\nimport os\n'))
        self.assertFalse(is_helper('\n' * 10 + '# sigil-ui: helper\n'))
        self.assertFalse(is_helper('import os\n'))


class PyCheckTest(unittest.TestCase):
    def test_reports_line_of_syntax_error(self):
        from sigil_ui.model.pycheck import syntax_problem
        self.assertIsNone(syntax_problem('x = 1\n'))
        self.assertEqual(syntax_problem('x = 1\ndef (:\n').line, 2)


class RepositoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Repository(FsStore(Path(self.tmp.name)))

    def test_rename_rewrites_dependants(self):
        self.repo.create('lib')
        self.repo.create('app')
        app = self.repo.get('app')
        app['manifest']['depends'] = ['lib']
        app['commands']['root']['def']['inherit'] = ['lib']
        self.repo.save('app', app, app['revision'])
        lib = self.repo.get('lib')
        lib['commands']['root']['def']['name'] = 'lib2'
        self.repo.save('lib', lib, lib['revision'])
        renamed = self.repo.get('app')
        self.assertEqual(renamed['manifest']['depends'], ['lib2'])
        self.assertEqual(renamed['commands']['root']['def']['inherit'], ['lib2'])

    def test_any_file_type_in_a_directory_is_editable_and_binaries_survive(self):
        self.repo.create('assets')
        (Path(self.tmp.name) / 'assets' / 'data').mkdir()
        (Path(self.tmp.name) / 'assets' / 'data' / 'blob.bin').write_bytes(b'\xff\xfe\x00')
        view = self.repo.get('assets')
        view['scripts']['data/notes.json'] = '{}'
        self.assertNotIn('yml/root.yml', view['scripts'])
        self.repo.save('assets', view, view['revision'])
        self.assertIn('data/notes.json', self.repo.get('assets')['scripts'])
        self.assertEqual((Path(self.tmp.name) / 'assets' / 'data' / 'blob.bin').read_bytes(), b'\xff\xfe\x00')

    def test_validation_reaches_dependencies_of_dependencies(self):
        for name in ('a', 'b', 'c'):
            self.repo.create(name)
        for name, dep in (('a', 'b'), ('b', 'c')):
            view = self.repo.get(name)
            view['manifest']['depends'] = [dep]
            self.repo.save(name, view, None)
        self.repo.store.delete('c')
        messages = [d['message'] for d in self.repo.validate('a', self.repo.get('a'))]
        self.assertTrue(any('"c" is not in the repository' in m for m in messages), messages)


if __name__ == '__main__':
    unittest.main()
