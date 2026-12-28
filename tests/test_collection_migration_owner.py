"""A deleted account's sigil is not re-owned by the .collections.json import. Run with:  python3 -B -m unittest tests.test_collection_migration_owner"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui.auth.models import SigilMeta  # noqa: E402
from sigil_ui.auth.service import AuthService  # noqa: E402
from sigil_ui.auth.store import AuthStore  # noqa: E402


class MigrationOwnerTest(unittest.TestCase):
    def test_deleted_users_sigil_stays_unowned_when_the_file_is_still_there(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data = Path(tmp.name)
        store = AuthStore(data / 'auth.sqlite')
        auth = AuthService(store)
        auth.create_user('root', 'correct horse', 'admin')
        auth.create_user('bob', 'correct horse')
        (data / 's').mkdir()
        store.save_meta(SigilMeta('s', 'bob', 'private'))
        auth.delete_own_account('bob', 'correct horse')  # s keeps its record, owner now null
        path = data / '.collections.json'
        path.write_text(json.dumps({'s': 'Misc'}), encoding='utf-8')
        store.migrate_collections_json(path)
        self.assertNotIn('s', store.collection_of_sigils())
        self.assertIsNone(store.meta('s').owner)


if __name__ == '__main__':
    unittest.main()
