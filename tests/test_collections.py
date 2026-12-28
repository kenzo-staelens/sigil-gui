"""Collections: store rules, permissions, HTTP handlers, search facets, preferences, migration, cascades, accounts off.

Run with:  python3 -B -m unittest discover -s tests
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui.auth.access import AccessControl  # noqa: E402
from sigil_ui.auth.collection_store import CollectionNotEmpty  # noqa: E402
from sigil_ui.auth.models import LOCAL, Principal, SigilMeta  # noqa: E402
from sigil_ui.auth.service import AuthService  # noqa: E402
from sigil_ui.auth.store import AuthStore  # noqa: E402
from sigil_ui.errors import AppError  # noqa: E402
from sigil_ui.repository import Repository  # noqa: E402
from sigil_ui.store.fs_store import FsStore  # noqa: E402
from sigil_ui.web.handlers.collection_handlers import CollectionHandlers  # noqa: E402
from sigil_ui.web.handlers.sigil_handlers import MAX_FACETS, SigilHandlers  # noqa: E402
from sigil_ui.web.http import Request  # noqa: E402
from sigil_ui.web.server import build_router  # noqa: E402

PASSWORD = 'correct horse'


class Base(unittest.TestCase):
    """Accounts, team 'ops' (olga owner, bob admin, carol and root members; dave outside), and a sigil store on disk."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.store = AuthStore(self.data / '.auth.sqlite')
        self.auth = AuthService(self.store)
        for name in ('olga', 'bob', 'carol', 'dave', 'alice'):
            self.auth.create_user(name, PASSWORD)
        self.auth.create_user('root', PASSWORD, 'admin')  # the first admin, also a plain member of ops
        self.auth.create_user('boss', PASSWORD, 'admin')  # site admin, in no team
        self.ops = self.store.add_team('ops', 'olga')
        self.store.set_member(self.ops, 'bob', 'admin')
        self.store.set_member(self.ops, 'carol', 'member')
        self.store.set_member(self.ops, 'root', 'member')
        self.repo = Repository(FsStore(self.data))
        self.access = AccessControl(self.store)
        self.coll = CollectionHandlers(self.repo, self.access)
        self.sig = SigilHandlers(self.repo, self.access)

    def who(self, name: str) -> Principal:
        role = next(u.role for u in self.store.users() if u.name == name)
        return Principal(name, role, self.store.team_ids_of(name), team_roles=self.store.team_roles_of(name))

    def send(self, handler, who: Principal, body=None, query=None, **params) -> tuple[int, object]:
        data = json.dumps(body).encode() if body is not None else b''
        try:
            response = handler(Request('POST', '/', query or {}, data, params, principal=who))
        except AppError as e:
            return e.status, {'error': e.message}
        return response.status, json.loads(response.body) if response.body else None

    def make(self, who: str, name: str, parent_id: int | None = None, owner_team: int | None = None) -> int:
        body: dict = {'name': name}
        if parent_id is not None:
            body['parent_id'] = parent_id
        if owner_team is not None:
            body['owner_team'] = owner_team
        status, data = self.send(self.coll.create, self.who(who), body)
        self.assertEqual(status, 201, data)
        return data['id']

    def sigil(self, owner: str, name: str) -> None:
        self.repo.create(name)
        self.access.created(self.who(owner), name)

    def assign(self, who: str, name: str, collection_id: int | None) -> tuple[int, object]:
        return self.send(self.coll.set_sigil_collection, self.who(who), {'collection_id': collection_id}, name=name)


# -- store rules -------------------------------------------------------------------------------------------------------
class StoreRulesTest(Base):
    def test_names_are_normalised_and_unique_among_siblings(self):
        root = self.store.add_collection('  Big   Team ', None, 'alice', None)
        self.assertEqual(self.store.collection(root)['name'], 'Big Team')
        with self.assertRaises(AppError) as caught:
            self.store.add_collection('big team', None, 'alice', None)
        self.assertEqual(caught.exception.status, 409)
        self.store.add_collection('big team', root, 'alice', None)  # another parent: fine
        self.store.add_collection('Big Team', None, 'bob', None)  # another owner: fine

    def test_name_and_description_validation(self):
        for name in ('', '   ', 'x' * 61, 5):
            with self.subTest(name=name), self.assertRaises(AppError) as caught:
                self.store.add_collection(name, None, 'alice', None)
            self.assertEqual(caught.exception.status, 422)
        with self.assertRaises(AppError) as caught:
            self.store.add_collection('ok', None, 'alice', None, 'd' * 501)
        self.assertEqual(caught.exception.status, 422)

    def test_depth_limit_is_five_levels(self):
        parent = None
        for depth in range(1, 6):
            parent = self.store.add_collection(f'level {depth}', parent, 'alice', None)
            self.assertEqual(self.store.collection(parent)['depth'], depth)
        with self.assertRaises(AppError) as caught:
            self.store.add_collection('six', parent, 'alice', None)
        self.assertEqual((caught.exception.status, caught.exception.message), (422, 'too deep (max 5 levels)'))

    def test_move_counts_the_whole_subtree_against_the_depth_limit(self):
        x = self.store.add_collection('X', None, 'alice', None)
        y = self.store.add_collection('Y', x, 'alice', None)
        z = self.store.add_collection('Z', y, 'alice', None)  # depth 3
        q = self.store.add_collection('Q', None, 'alice', None)
        self.store.add_collection('Q2', self.store.add_collection('Q1', q, 'alice', None), 'alice', None)  # Q subtree: 3 tall
        deep = self.store.add_collection('deep', z, 'alice', None)  # depth 4
        r = self.store.add_collection('R', None, 'alice', None)
        r1 = self.store.add_collection('R1', r, 'alice', None)  # R subtree: 2 tall
        with self.assertRaises(AppError) as caught:
            self.store.update_collection(q, parent_id=deep)  # Q would sit at depth 5 with 3 levels below: 4 + 3 > 5
        self.assertEqual(caught.exception.status, 422)
        self.store.update_collection(r, parent_id=z)  # R at depth 4, R1 at depth 5: allowed
        self.assertEqual(self.store.collection(r1)['depth'], 5)

    def test_cannot_move_a_collection_into_itself_or_its_subtree(self):
        a = self.store.add_collection('A', None, 'alice', None)
        b = self.store.add_collection('B', a, 'alice', None)
        for target in (a, b):
            with self.subTest(target=target), self.assertRaises(AppError) as caught:
                self.store.update_collection(a, parent_id=target)
            self.assertEqual((caught.exception.status, caught.exception.message),
                             (422, 'cannot move a collection into itself'))

    def test_move_needs_the_same_owner(self):
        mine = self.store.add_collection('Mine', None, 'alice', None)
        team = self.store.add_collection('Team', None, None, self.ops)
        with self.assertRaises(AppError) as caught:
            self.store.update_collection(mine, parent_id=team)
        self.assertEqual(caught.exception.status, 422)
        with self.assertRaises(AppError) as caught:
            self.store.add_collection('kid', team, 'alice', None)
        self.assertEqual(caught.exception.status, 422)

    def test_update_changes_only_the_fields_sent(self):
        c = self.store.add_collection('Ops', None, 'alice', None, 'keep me')
        child = self.store.add_collection('Kid', c, 'alice', None)
        self.store.update_collection(child, name='Kid 2')
        self.assertEqual((self.store.collection(child)['name'], self.store.collection(child)['parent_id']), ('Kid 2', c))
        self.store.update_collection(child, parent_id=None)  # explicit None moves to the top level
        self.assertIsNone(self.store.collection(child)['parent_id'])
        self.assertEqual(self.store.collection(c)['description'], 'keep me')

    def test_rename_into_a_taken_sibling_name_is_409(self):
        self.store.add_collection('One', None, 'alice', None)
        two = self.store.add_collection('Two', None, 'alice', None)
        with self.assertRaises(AppError) as caught:
            self.store.update_collection(two, name='one')
        self.assertEqual(caught.exception.status, 409)

    def test_delete_refuses_a_non_empty_collection_and_cascade_unassigns(self):
        root = self.store.add_collection('Root', None, 'alice', None)
        child = self.store.add_collection('Child', root, 'alice', None)
        self.store.set_sigil_collection('s1', root)
        self.store.set_sigil_collection('s2', child)
        with self.assertRaises(CollectionNotEmpty) as caught:
            self.store.delete_collection(root)
        self.assertEqual((caught.exception.children, caught.exception.sigils), (1, 2))
        self.store.delete_collection(root, cascade=True)
        self.assertEqual(self.store.collection_of_sigils(), {})
        with self.assertRaises(AppError):
            self.store.collection(child)

    def test_sigil_renames_and_deletes_follow_the_assignment(self):
        cid = self.store.add_collection('Box', None, 'alice', None)
        other = self.store.add_collection('Other', None, 'alice', None)
        self.store.set_sigil_collection('a', cid)
        self.store.rename_meta('a', 'b')
        self.assertEqual(self.store.collection_of_sigils(), {'b': cid})
        self.store.set_sigil_collection('x', other)
        self.store.rename_meta('b', 'x')  # the new name's stale assignment is replaced
        self.assertEqual(self.store.collection_of_sigils(), {'x': cid})
        self.store.delete_meta('x')
        self.assertEqual(self.store.collection_of_sigils(), {})

    def test_assigning_to_an_unknown_collection_is_404(self):
        with self.assertRaises(AppError) as caught:
            self.store.set_sigil_collection('a', 999)
        self.assertEqual(caught.exception.status, 404)

    def test_team_deletion_drops_its_collections_and_assignments(self):
        team_root = self.store.add_collection('Ops', None, None, self.ops)
        self.store.set_sigil_collection('opssig', team_root)
        self.store.set_sigil_collection('mine', self.store.add_collection('Mine', None, 'alice', None))
        self.store.delete_team(self.ops)
        self.assertEqual(set(self.store.collection_of_sigils()), {'mine'})
        with self.assertRaises(AppError):
            self.store.collection(team_root)

    def test_user_deletion_drops_personal_collections_but_keeps_sigils(self):
        self.sigil('alice', 'alices')
        mine = self.store.add_collection('Mine', None, 'alice', None)
        self.store.set_sigil_collection('alices', mine)
        self.store.delete_user('alice')
        self.assertEqual(self.store.collection_of_sigils(), {})
        with self.assertRaises(AppError):
            self.store.collection(mine)
        self.assertTrue(self.repo.store.exists('alices'))


# -- permissions and the HTTP handlers --------------------------------------------------------------------------------
class World(Base):
    """Two personal owners, the ops team with a tree and a shared sigil, and one unowned sigil."""

    def setUp(self):
        super().setUp()
        self.ops_root = self.make('olga', 'Ops', owner_team=self.ops)
        self.ops_tools = self.make('olga', 'Tools', parent_id=self.ops_root)
        self.carol_box = self.store.add_collection('Carol stuff', None, 'carol', None)
        self.alice_root = self.store.add_collection('Alice root', None, 'alice', None)
        self.sigil('alice', 'alices')
        self.sigil('carol', 'carolsig')
        self.sigil('olga', 'opssig')
        self.store.save_meta(SigilMeta('opssig', 'olga', 'team', frozenset({self.ops})))  # shared with ops members
        self.repo.create('loose')  # no owner record: only admins see it
        self.store.set_sigil_collection('alices', self.alice_root)
        self.store.set_sigil_collection('carolsig', self.carol_box)
        self.store.set_sigil_collection('opssig', self.ops_tools)


class MatrixTest(World):
    """Who may view, create, edit and place what, plus the sigil handlers that touch collections."""

    def test_team_roles_decide_who_may_view_and_create_in_the_team(self):
        for name in ('olga', 'bob', 'carol', 'root', 'boss'):
            with self.subTest(view=name):
                self.assertEqual(self.send(self.coll.get, self.who(name), id=self.ops_root)[0], 200)
        self.assertEqual(self.send(self.coll.get, self.who('dave'), id=self.ops_root)[0], 404)
        expected = {'olga': 201, 'bob': 201, 'boss': 201, 'carol': 403, 'root': 403, 'dave': 403}
        for name, status in expected.items():
            with self.subTest(create=name):
                got, data = self.send(self.coll.create, self.who(name), {'name': f'by {name}', 'owner_team': self.ops})
                self.assertEqual(got, status, data)

    def test_outsider_cannot_create_under_a_team_collection_and_gets_404(self):
        self.assertEqual(self.send(self.coll.create, self.who('dave'), {'name': 'x', 'parent_id': self.ops_root})[0], 404)

    def test_personal_collections_belong_to_their_owner_and_site_admins(self):
        self.assertEqual(self.send(self.coll.update, self.who('dave'), {'name': 'no'}, id=self.alice_root)[0], 404)
        self.assertEqual(self.send(self.coll.update, self.who('bob'), {'name': 'no'}, id=self.alice_root)[0], 404)
        self.assertEqual(self.send(self.coll.delete, self.who('dave'), id=self.alice_root)[0], 404)
        self.assertEqual(self.send(self.coll.update, self.who('alice'), {'name': 'Alice 2'}, id=self.alice_root)[0], 200)
        self.assertEqual(self.send(self.coll.update, self.who('boss'), {'name': 'Alice 3'}, id=self.alice_root)[0], 200)

    def test_team_member_cannot_edit_the_team_collection(self):
        self.assertEqual(self.send(self.coll.update, self.who('carol'), {'name': 'no'}, id=self.ops_tools)[0], 403)
        self.assertEqual(self.send(self.coll.update, self.who('bob'), {'name': 'Tooling'}, id=self.ops_tools)[0], 200)

    def test_member_may_only_place_sigils_they_manage(self):
        self.sigil('olga', 'olgaother')
        self.assertEqual(self.assign('carol', 'carolsig', self.ops_tools)[0], 200)
        self.assertEqual(self.assign('carol', 'opssig', self.ops_root)[0], 403)  # shared with carol, not hers
        self.assertEqual(self.assign('bob', 'opssig', self.ops_root)[0], 200)  # team admin
        self.assertEqual(self.assign('boss', 'carolsig', self.ops_tools)[0], 200)  # site admin, not in the team

    def test_placing_needs_a_viewable_sigil_and_a_viewable_collection(self):
        self.sigil('carol', 'pub')
        self.store.save_meta(SigilMeta('pub', 'carol', 'public'))
        self.assertEqual(self.assign('dave', 'pub', self.ops_tools)[0], 404)  # collection not viewable
        self.assertEqual(self.assign('dave', 'carolsig', self.ops_tools)[0], 404)  # sigil not viewable

    def test_unassign_needs_the_sigil_or_the_collection(self):
        self.assertEqual(self.send(self.coll.set_sigil_collection, self.who('carol'), {'collection_id': None},
                                   name='opssig')[0], 403)
        status, data = self.send(self.coll.set_sigil_collection, self.who('carol'), {'collection_id': None}, name='carolsig')
        self.assertEqual((status, data), (200, {'collection': None}))

    def test_assignment_response_carries_the_path(self):
        status, data = self.assign('bob', 'opssig', self.ops_tools)
        self.assertEqual(data, {'collection': {'id': self.ops_tools, 'name': 'Tools', 'path': 'Ops / Tools'}})

    def test_list_counts_only_sigils_the_actor_can_list(self):
        status, body = self.send(self.coll.list, self.who('olga'))
        by_name = {c['name']: c for c in body['items']}
        self.assertEqual((by_name['Ops']['sigil_count'], by_name['Ops']['subtree_count']), (0, 1))
        self.assertEqual((by_name['Tools']['sigil_count'], by_name['Tools']['depth']), (1, 2))
        self.assertTrue(by_name['Ops']['can_manage'])
        status, body = self.send(self.coll.list, self.who('carol'))
        by_name = {c['name']: c for c in body['items']}
        self.assertEqual(set(by_name), {'Ops', 'Tools', 'Carol stuff'})
        self.assertEqual((by_name['Ops']['can_manage'], by_name['Ops']['can_use']), (False, True))
        self.assertNotIn('Alice root', by_name)

    def test_list_query_and_limit(self):
        self.assertEqual(self.send(self.coll.list, self.who('olga'), query={'limit': '1'})[1]['total'], 2)
        self.assertEqual([c['name'] for c in self.send(self.coll.list, self.who('olga'), query={'q': 'tool'})[1]['items']],
                         ['Tools'])
        self.assertEqual(self.send(self.coll.list, self.who('olga'), query={'limit': 'x'})[0], 422)

    def test_get_returns_ancestors_root_first(self):
        status, data = self.send(self.coll.get, self.who('olga'), id=self.ops_tools)
        self.assertEqual(data['ancestors'], [{'id': self.ops_root, 'name': 'Ops'}, {'id': self.ops_tools, 'name': 'Tools'}])

    def test_create_validation_and_sibling_clash(self):
        self.assertEqual(self.send(self.coll.create, self.who('olga'), {'name': 'tools', 'parent_id': self.ops_root})[0], 409)
        self.assertEqual(self.send(self.coll.create, self.who('olga'), {'name': 'x', 'owner_team': 999})[0], 404)
        self.assertEqual(self.send(self.coll.create, self.who('olga'), {'name': 'x', 'parent_id': 'a'})[0], 422)
        self.assertEqual(self.send(self.coll.create, self.who('olga'), [1])[0], 422)

    def test_child_takes_the_parent_owner(self):
        status, data = self.send(self.coll.create, self.who('alice'),
                                 {'name': 'Kid', 'parent_id': self.alice_root, 'owner_team': self.ops})
        self.assertEqual((status, data['owner']['type'], data['owner']['id']), (201, 'user', 'alice'))

    def test_patch_partial_and_move_to_top(self):
        self.assertEqual(self.send(self.coll.update, self.who('olga'), {'name': 'Tooling'}, id=self.ops_tools)[1]['parent_id'],
                         self.ops_root)
        status, data = self.send(self.coll.update, self.who('olga'), {'parent_id': None}, id=self.ops_tools)
        self.assertEqual((status, data['parent_id']), (200, None))
        self.assertEqual(self.send(self.coll.update, self.who('olga'), {'parent_id': 'x'}, id=self.ops_tools)[0], 422)
        self.assertEqual(self.send(self.coll.update, self.who('olga'), [], id=self.ops_tools)[0], 422)

    def test_sigil_create_into_a_collection(self):
        status, data = self.send(self.sig.create, self.who('alice'), {'name': 'newsig', 'collection_id': self.alice_root})
        self.assertEqual(status, 201)
        self.assertEqual(data['collection'], {'id': self.alice_root, 'name': 'Alice root', 'path': 'Alice root'})
        self.assertEqual(self.send(self.sig.create, self.who('carol'), {'name': 'carolnew', 'collection_id': self.ops_tools})[0],
                         201)

    def test_outsider_creating_into_a_collection_creates_nothing(self):
        self.assertEqual(self.send(self.sig.create, self.who('dave'), {'name': 'sneaky', 'collection_id': self.ops_tools})[0],
                         404)
        self.assertFalse(self.repo.store.exists('sneaky'))
        self.assertEqual(self.send(self.sig.create, self.who('alice'), {'name': 'bad', 'collection_id': '3'})[0], 422)
        self.assertFalse(self.repo.store.exists('bad'))

    def test_deleting_a_sigil_drops_its_assignment(self):
        self.assertEqual(self.send(self.sig.delete, self.who('alice'), name='alices')[0], 204)
        self.assertNotIn('alices', self.store.collection_of_sigils())

    def test_renaming_a_sigil_moves_its_assignment(self):
        view = self.repo.get('alices')
        view['commands']['root']['def']['name'] = 'renamed'  # a sigil is named after its root command
        status, data = self.send(self.sig.save, self.who('alice'), {'view': view, 'revision': view['revision']}, name='alices')
        self.assertEqual((status, data['view']['name']), (200, 'renamed'), data)
        self.assertEqual(self.store.collection_of_sigils()['renamed'], self.alice_root)
        self.assertNotIn('alices', self.store.collection_of_sigils())


class SearchTest(World):
    def names(self, who: str, **query) -> list[str]:
        status, body = self.send(self.sig.search, self.who(who), query={'scope': 'all', **query})
        self.assertEqual(status, 200, body)
        return [s['name'] for s in body['items']]

    def test_collection_filter_includes_descendants_unless_include_sub_is_0(self):
        self.assertEqual(self.names('olga', collection=str(self.ops_root)), ['opssig'])
        self.assertEqual(self.names('olga', collection=str(self.ops_root), include_sub='0'), [])
        self.assertEqual(self.names('olga', collection=str(self.ops_tools), include_sub='0'), ['opssig'])

    def test_none_selects_sigils_in_no_collection(self):
        self.assertEqual(self.names('boss', collection='__none__'), ['loose'])

    def test_unknown_or_unviewable_collection_is_empty(self):
        self.assertEqual(self.names('dave', collection=str(self.ops_root)), [])
        self.assertEqual(self.names('olga', collection='9999'), [])
        self.assertEqual(self.names('olga', collection='nope'), [])

    def test_facets_keep_matches_with_their_ancestors(self):
        status, body = self.send(self.sig.search, self.who('olga'), query={'cq': 'tools'})
        self.assertEqual([(c['name'], c.get('context', False)) for c in body['collections']],
                         [('Ops', True), ('Tools', False)])
        self.assertEqual(body['collections_total'], 2)

    def test_selected_collection_and_ancestors_stay_in_facets(self):
        status, body = self.send(self.sig.search, self.who('olga'), query={'cq': 'zzz', 'collection': str(self.ops_tools)})
        self.assertEqual([c['name'] for c in body['collections']], ['Ops', 'Tools'])

    def test_total_counts_the_selected_chain_when_cq_excludes_it(self):
        status, body = self.send(self.sig.search, self.who('olga'), query={'cq': 'zzz', 'collection': str(self.ops_tools)})
        self.assertEqual((len(body['collections']), body['collections_total']), (2, 2))

    def test_facet_cap_is_roots_first_and_keeps_the_selection(self):
        tops = [self.store.add_collection(f'r{i:02}', None, 'alice', None) for i in range(35)]
        under = self.store.add_collection('Under r34', tops[-1], 'alice', None)
        total = len(self.store.collections('boss', frozenset(), True))
        status, body = self.send(self.sig.search, self.who('boss'), query={})
        self.assertEqual((len(body['collections']), body['collections_total']), (MAX_FACETS, total))
        self.assertEqual(all(c['depth'] == 1 for c in body['collections']), True)
        status, body = self.send(self.sig.search, self.who('boss'), query={'collection': str(under)})
        names = [c['name'] for c in body['collections']]
        self.assertEqual(len(names), MAX_FACETS + 2)
        self.assertIn('r34', names)
        self.assertIn('Under r34', names)

    def test_counts_cover_listed_sigils_and_outsiders_see_no_team_facets(self):
        status, body = self.send(self.sig.search, self.who('olga'), query={})
        counts = {c['name']: (c['count'], c['subtree_count']) for c in body['collections']}
        self.assertEqual(counts['Ops'], (0, 1))
        status, body = self.send(self.sig.search, self.who('dave'), query={})
        self.assertNotIn('Ops', [c['name'] for c in body['collections']])


class PreferencesTest(World):
    def test_default_collection_id_must_be_usable_by_the_account(self):
        cases = [('alice', self.alice_root, True), ('bob', self.alice_root, False), ('carol', self.ops_tools, True),
                 ('dave', self.ops_tools, False), ('olga', self.ops_tools, True), ('alice', 999, False),
                 ('alice', True, False)]
        for name, cid, ok in cases:
            with self.subTest(name=name, cid=cid):
                if ok:
                    self.assertEqual(self.auth.update_preferences(name, {'default_collection_id': cid})['default_collection_id'],
                                     cid)
                else:
                    with self.assertRaises(AppError) as caught:
                        self.auth.update_preferences(name, {'default_collection_id': cid})
                    self.assertEqual(caught.exception.status, 400)

    def test_clearing_and_stale_ids(self):
        self.auth.update_preferences('alice', {'default_collection_id': self.alice_root})
        self.store.delete_collection(self.alice_root, cascade=True)
        saved = self.auth.update_preferences('alice', {'theme': 'paper'})  # stale ids are not re-checked on other saves
        self.assertEqual((saved['theme'], saved['default_collection_id']), ('paper', self.alice_root))
        self.assertEqual(self.auth.update_preferences('alice', {'default_collection_id': None})['default_collection_id'], '')


class MigrationTest(Base):
    def setUp(self):
        super().setUp()
        for name in ('a', 'b', 'c'):
            self.repo.create(name)
        self.store.save_meta(SigilMeta('a', 'alice', 'private'))
        self.store.save_meta(SigilMeta('c', 'bob', 'private'))  # 'b' has no owner record
        self.path = self.data / '.collections.json'
        self.payload = {'a': 'Ops tools', 'b': 'Ops tools', 'c': 'Misc', 'ghost': 'Gone'}  # 'ghost' is not on disk
        self.path.write_text(json.dumps(self.payload), encoding='utf-8')

    def migrate(self) -> None:
        self.store.migrate_collections_json(self.path)

    def count(self) -> int:
        return len(self.store.collections('boss', frozenset(), True))

    def test_owner_or_first_admin_then_the_file_is_renamed(self):
        self.migrate()
        assigned = self.store.collection_of_sigils()
        self.assertEqual(set(assigned), {'a', 'b', 'c'})
        self.assertEqual(self.store.collection(assigned['a'])['owner'], {'type': 'user', 'id': 'alice', 'name': 'alice'})
        self.assertEqual(self.store.collection(assigned['b'])['owner']['id'], 'root')
        self.assertNotEqual(assigned['a'], assigned['b'])
        self.assertEqual(self.store.collection(assigned['c'])['name'], 'Misc')
        self.assertNotIn('Gone', [c['name'] for c in self.store.collections('boss', frozenset(), True)])
        self.assertFalse(self.path.exists())
        self.assertEqual(json.loads(self.path.with_name('.collections.json.migrated').read_text(encoding='utf-8')), self.payload)

    def test_second_run_changes_nothing(self):
        self.migrate()
        before, assigned = self.count(), self.store.collection_of_sigils()
        self.path.write_text(json.dumps(self.payload), encoding='utf-8')  # the same import again
        self.migrate()
        self.assertEqual((self.count(), self.store.collection_of_sigils()), (before, assigned))

    def test_reuses_an_existing_personal_root_of_the_same_name(self):
        existing = self.store.add_collection('ops TOOLS', None, 'alice', None)
        self.migrate()
        self.assertEqual(self.store.collection_of_sigils()['a'], existing)
        self.assertEqual(len([c for c in self.store.collections('alice', frozenset(), False) if c['owner']['id'] == 'alice']), 1)

    def test_keeps_an_assignment_made_since(self):
        elsewhere = self.store.add_collection('Elsewhere', None, 'alice', None)
        self.store.set_sigil_collection('a', elsewhere)
        self.migrate()
        self.assertEqual(self.store.collection_of_sigils()['a'], elsewhere)

    def test_unowned_sigil_waits_for_an_admin(self):
        self.store.update_user('root', role='user')
        self.store.update_user('boss', role='user')
        self.migrate()
        self.assertEqual(set(self.store.collection_of_sigils()), {'a', 'c'})
        self.assertTrue(self.path.exists())  # kept for a retry
        self.store.update_user('boss', role='admin')
        self.migrate()
        self.assertEqual(self.store.collection(self.store.collection_of_sigils()['b'])['owner']['id'], 'boss')
        self.assertFalse(self.path.exists())

    def test_unreadable_file_is_left_alone(self):
        self.path.write_text('{not json', encoding='utf-8')
        self.migrate()
        self.assertEqual(self.store.collection_of_sigils(), {})
        self.assertTrue(self.path.exists())


class CascadeTest(World):
    def test_delete_endpoint_reports_counts_then_cascades(self):
        status, body = self.send(self.coll.delete, self.who('olga'), id=self.ops_root)
        self.assertEqual(status, 409)
        self.assertEqual((body['children'], body['sigils']), (1, 1))
        self.assertEqual(self.send(self.coll.delete, self.who('olga'), query={'cascade': '1'}, id=self.ops_root)[0], 204)
        self.assertNotIn('opssig', self.store.collection_of_sigils())
        self.assertTrue(self.repo.store.exists('opssig'))  # sigils are never deleted

    def test_empty_collection_deletes_without_cascade(self):
        empty = self.make('alice', 'Empty')
        self.assertEqual(self.send(self.coll.delete, self.who('alice'), id=empty)[0], 204)

    def test_team_deletion_via_the_store_drops_the_team_collections(self):
        self.store.delete_team(self.ops)
        self.assertNotIn('opssig', self.store.collection_of_sigils())
        self.assertEqual(self.store.collection_of_sigils()['carolsig'], self.carol_box)


class AccountsOffTest(Base):
    def test_collection_routes_answer_404(self):
        router = build_router(self.repo, AuthService(None), AccessControl(None))
        routes = [('GET', '/api/collections'), ('POST', '/api/collections'), ('GET', '/api/collections/1'),
                  ('PATCH', '/api/collections/1'), ('DELETE', '/api/collections/1'), ('PUT', '/api/sigils/a/collection')]
        for method, path in routes:
            with self.subTest(route=f'{method} {path}'):
                resolved = router.resolve(Request(method, path, {}, b'{}', principal=LOCAL))
                self.assertIsNotNone(resolved)
                handler, routed = resolved
                with self.assertRaises(AppError) as caught:
                    handler(routed)
                self.assertEqual(caught.exception.status, 404)

    def test_sigil_payload_has_no_collection(self):
        self.repo.create('plain')
        sig = SigilHandlers(self.repo, AccessControl(None))
        status, body = self.send(sig.list, LOCAL)
        self.assertEqual((status, body[0]['collection'], body[0]['collection_path']), (200, None, None))

    def test_create_ignores_collection_id(self):
        sig = SigilHandlers(self.repo, AccessControl(None))
        status, data = self.send(sig.create, LOCAL, {'name': 'made', 'collection_id': 1})
        self.assertEqual((status, data['collection']), (201, None))


if __name__ == '__main__':
    unittest.main()
