import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui.auth.models import Principal  # noqa: E402
from sigil_ui.auth.store import AuthStore  # noqa: E402
from sigil_ui.auth.teams import TeamService  # noqa: E402
from sigil_ui.errors import AppError  # noqa: E402
from sigil_ui.search import search  # noqa: E402


class TeamSearchTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = AuthStore(Path(tmp.name) / 'a.sqlite')
        for name in ['alice', 'root', 'zed'] + [f'u{i:02}' for i in range(40)]:
            self.store.add_user(name, 'x', 'user')
        self.big = self.store.add_team('big', 'zed')
        self.store.set_member(self.big, 'alice', 'admin')
        for i in range(40):
            self.store.set_member(self.big, f'u{i:02}', 'member')
        for i in range(30):
            self.store.add_team(f'team{i:02}', 'alice')
        self.service = TeamService(self.store)
        self.alice = Principal('alice', 'user', self.store.team_ids_of('alice'))
        self.root = Principal('root', 'admin', frozenset())
        self.stranger = Principal('u01', 'user', frozenset())

    def test_search_pages_and_scopes_to_membership(self):
        page = self.service.search(self.alice, '', 2, 20)
        self.assertEqual((page['total'], page['pages'], len(page['items'])), (31, 2, 11))
        self.assertNotIn('members', page['items'][0])
        self.assertEqual(self.service.search(self.stranger, '', 1, 20)['total'], 1)  # u01 is in 'big'
        self.assertEqual(self.service.search(self.root, '', 1, 500)['per_page'], 100)
        self.assertIsNone(self.service.search(self.root, 'big', 1, 20)['items'][0]['my_role'])

    def test_search_ranks_and_tolerates_typos(self):
        self.assertEqual(self.service.search(self.alice, 'team07', 1, 5)['items'][0]['name'], 'team07')
        self.assertEqual(self.service.search(self.alice, 'tm07', 1, 5)['items'][0]['name'], 'team07')

    def test_detail_caps_members_in_role_order(self):
        detail = self.service.detail(self.alice, self.big)
        self.assertEqual((detail['member_count'], len(detail['members']), detail['members_truncated']), (42, 25, True))
        self.assertEqual([m['role'] for m in detail['members'][:2]], ['owner', 'admin'])

    def test_members_page_filter_and_visibility(self):
        page = self.service.members(self.alice, self.big, '', 2, 25)
        self.assertEqual((page['total'], page['pages'], len(page['items'])), (42, 2, 17))
        self.assertEqual([m['name'] for m in self.service.members(self.alice, self.big, 'u3', 1, 25)['items']][:2], ['u30', 'u31'])
        self.assertEqual(self.service.members(self.root, self.big, '', 1, 25)['total'], 42)
        other = Principal('nobody', 'user', frozenset())
        with self.assertRaises(AppError):
            self.service.members(other, self.big, '', 1, 25)
        with self.assertRaises(AppError):
            self.service.detail(other, self.big)


class GenericSearchTest(unittest.TestCase):
    def test_custom_key_without_extra(self):
        items = [{'label': 'Zebra'}, {'label': 'apple'}]
        self.assertEqual([i['label'] for i in search(items, '', key='label', extra=())], ['apple', 'Zebra'])
        self.assertEqual(search(items, 'zbr', key='label', extra=()), [{'label': 'Zebra'}])


if __name__ == '__main__':
    unittest.main()
