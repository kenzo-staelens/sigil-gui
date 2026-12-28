"""Rich sigil rows: the ``rich_rows`` preference and the ``updated`` / ``used_by`` summary fields.

Run with:  python3 -B -m unittest discover -s tests -p test_row_meta.py
"""

import json
import sys
import tempfile
import unittest
from datetime import datetime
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


class RowPreferenceTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = AuthStore(Path(tmp.name) / '.auth.sqlite')
        self.auth = AuthService(self.store)
        self.auth.create_user('alice', PASSWORD)

    def test_rich_rows_is_on_by_default_and_saved_as_a_flag(self):
        self.assertIs(self.auth.preferences('alice')['rich_rows'], True)
        self.assertIs(self.auth.update_preferences('alice', {'rich_rows': False})['rich_rows'], False)
        self.assertIs(self.auth.preferences('alice')['rich_rows'], False)

    def test_rich_rows_must_be_a_boolean(self):
        for bad in ({'rich_rows': 'no'}, {'rich_rows': 0}, {'rich_rows': None}):
            with self.assertRaises(AppError, msg=bad) as caught:
                self.auth.update_preferences('alice', bad)
            self.assertEqual(caught.exception.status, 400)
            self.assertIn('rich_rows must be true or false', caught.exception.message)
        self.assertIs(self.auth.preferences('alice')['rich_rows'], True)  # refused values change nothing

    def test_an_account_saved_before_the_key_existed_gets_the_default(self):
        self.store.save_preferences('alice', {'theme': 'paper'})
        self.assertIs(self.auth.preferences('alice')['rich_rows'], True)


class RowMetaSummaryTest(unittest.TestCase):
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
        # carol's lib is used by her own app and by dave's private app; carol cannot see dave's app
        for name, owner, depends in (('lib', 'carol', []), ('mine', 'carol', ['lib']), ('theirs', 'dave', ['lib'])):
            self.repo.create(name)
            view = self.repo.get(name)
            view['manifest']['depends'] = depends
            self.repo.save(name, view, None)
            self.access.created(Principal(owner, 'user'), name)

    def visible(self, who: str) -> dict[str, dict]:
        roles = self.store.team_roles_of(who)
        principal = Principal(who, 'user', frozenset(roles), team_roles=roles)
        rows = self.sig._visible_summaries(Request('GET', '/api/sigils', {}, b'', {}, principal=principal))
        return {row['name']: row for row in rows}

    def test_used_by_counts_only_dependants_the_viewer_can_see(self):
        self.assertEqual(self.visible('carol')['lib']['used_by'], 1)  # 'theirs' is hidden from carol
        self.assertNotIn('lib', self.visible('dave'))  # lib is private to carol
        self.assertEqual(self.visible('carol')['mine']['used_by'], 0)

    def test_author_from_the_manifest_reaches_the_list_and_search_payloads(self):
        view = self.repo.get('lib')
        view['manifest']['author'] = 'Carol'
        self.repo.save('lib', view, None)
        self.assertEqual(self.visible('carol')['lib']['author'], 'Carol')
        request = Request('GET', '/api/sigils/search', {'scope': 'all'}, b'', {}, principal=Principal('carol', 'user'))
        items = json.loads(self.sig.search(request).body)['items']
        self.assertEqual({i['name']: i['author'] for i in items}['lib'], 'Carol')

    def test_updated_is_an_aware_iso_time(self):
        stamp = datetime.fromisoformat(self.visible('carol')['lib']['updated'])
        self.assertIsNotNone(stamp.tzinfo)


if __name__ == '__main__':
    unittest.main()
