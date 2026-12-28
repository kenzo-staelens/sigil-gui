"""GET /api/graph?focus=<name>: only sigils the caller can see; unknown and unviewable focus answer the same 404.

Run with:  python3 -B -m unittest discover -s tests -p test_graph_focus_api.py
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui.auth.access import AccessControl  # noqa: E402
from sigil_ui.auth.models import Principal  # noqa: E402
from sigil_ui.auth.service import AuthService  # noqa: E402
from sigil_ui.auth.store import AuthStore  # noqa: E402
from sigil_ui.errors import AppError  # noqa: E402
from sigil_ui.repository import Repository  # noqa: E402
from sigil_ui.store.fs_store import FsStore  # noqa: E402
from sigil_ui.web.handlers.sigil_handlers import SigilHandlers  # noqa: E402
from sigil_ui.web.http import Request  # noqa: E402

PASSWORD = 'correct horse'


class GraphFocusApiTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data = Path(tmp.name)
        self.store = AuthStore(data / '.auth.sqlite')
        self.auth = AuthService(self.store)
        self.auth.create_user('carol', PASSWORD)
        self.auth.create_user('dave', PASSWORD)
        self.repo = Repository(FsStore(data))
        self.access = AccessControl(self.store)
        self.sig = SigilHandlers(self.repo, self.access)
        self.repo.create('mine')  # private to carol
        self.repo.create('theirs')  # private to dave
        self.access.created(Principal('carol', 'user'), 'mine')
        self.access.created(Principal('dave', 'user'), 'theirs')

    def graph(self, who: str, focus: str | None) -> tuple[int, dict]:
        roles = self.store.team_roles_of(who)
        principal = Principal(who, 'user', frozenset(roles), team_roles=roles)
        query = {} if focus is None else {'focus': focus}
        try:
            response = self.sig.graph(Request('GET', '/api/graph', query, b'', {}, principal=principal))
        except AppError as e:
            return e.status, {'error': e.message}
        return response.status, json.loads(response.body)

    def test_focus_on_a_visible_sigil_returns_it(self):
        status, data = self.graph('carol', 'mine')
        self.assertEqual(status, 200, data)
        self.assertEqual(data['focus'], 'mine')
        self.assertEqual([n['name'] for n in data['nodes']], ['mine'])

    def test_focus_on_a_sigil_you_cannot_see_is_404(self):
        self.assertEqual(self.graph('carol', 'theirs')[0], 404)

    def test_unknown_focus_is_404_with_the_same_answer(self):
        status, data = self.graph('carol', 'nowhere')
        self.assertEqual((status, data['error'].replace('nowhere', 'theirs')), (404, self.graph('carol', 'theirs')[1]['error']))

    def test_without_focus_the_visible_graph_is_returned(self):
        status, data = self.graph('carol', None)
        self.assertEqual(status, 200)
        self.assertEqual([n['name'] for n in data['nodes']], ['mine'])
        self.assertNotIn('focus', data)


if __name__ == '__main__':
    unittest.main()
