import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui.auth.store import AuthStore  # noqa: E402
from sigil_ui.search import page_of, search  # noqa: E402

SIGILS = [{'name': n, 'description': d, 'collection_path': c} for n, d, c in (
    ('snapshot', 'backups', 'Ops'), ('deploy', 'ship it', 'Ops'), ('snap-tools', '', None), ('misc', 'snapshot helper', None))]


class SearchTest(unittest.TestCase):
    def names(self, query):
        return [s['name'] for s in search(SIGILS, query)]

    def test_ranking_and_all_words_must_match(self):
        self.assertEqual(self.names('snapshot'), ['snapshot', 'misc'])  # name beats description
        self.assertEqual(self.names('snap ops'), ['snapshot'])  # collection counts as text
        self.assertEqual(self.names('nothing'), [])
        self.assertEqual(self.names(''), ['deploy', 'misc', 'snap-tools', 'snapshot'])

    def test_typo_tolerant_subsequence(self):
        self.assertEqual(self.names('snpshot'), ['snapshot'])

    def test_paging_clamps(self):
        self.assertEqual(page_of(list(range(5)), 9, 2), ([4], 3))
        self.assertEqual(page_of([], 1, 2), ([], 1))


class UserSearchTest(unittest.TestCase):
    def test_prefix_first_and_wildcards_are_literal(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = AuthStore(Path(tmp) / 'a.sqlite')
            for name in ('bob', 'abby', 'a_b', 'carol'):
                store.add_user(name, 'x', 'user')
            store.update_user('abby', disabled=True)
            self.assertEqual(store.search_users('b'), ['bob', 'a_b'])
            self.assertEqual(store.search_users('_'), ['a_b'])


if __name__ == '__main__':
    unittest.main()
