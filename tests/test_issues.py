"""Issues per sigil. Run with:  py -m unittest discover -s tests"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui.auth.access import AccessControl  # noqa: E402
from sigil_ui.auth.issue_store import default_label_color  # noqa: E402
from sigil_ui.auth.models import LOCAL, Principal  # noqa: E402
from sigil_ui.auth.service import AuthService  # noqa: E402
from sigil_ui.auth.store import AuthStore  # noqa: E402
from sigil_ui.errors import AppError  # noqa: E402
from sigil_ui.repository import Repository  # noqa: E402
from sigil_ui.store.fs_store import FsStore  # noqa: E402
from sigil_ui.web.handlers.auth_handlers import AuthHandlers  # noqa: E402
from sigil_ui.web.handlers.issue_handlers import IssueHandlers, LabelHandlers  # noqa: E402
from sigil_ui.web.http import Request  # noqa: E402


class IssueTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.store = AuthStore(self.dir / 'auth.sqlite')
        self.auth = AuthService(self.store)
        for name in ('alice', 'bob', 'carol', 'dave'):
            self.auth.create_user(name, 'correct horse')
        self.repo = Repository(FsStore(self.dir / 'sigils'))
        self.access = AccessControl(self.store)
        self.handlers = IssueHandlers(self.access, self.repo)
        self.alice, self.bob, self.carol = (self.who(n) for n in ('alice', 'bob', 'carol'))
        self.admin = Principal('root', 'admin')
        self.anon = Principal()
        self.repo.create('alpha')
        self.access.created(self.alice, 'alpha')

    def who(self, name):
        return Principal(name, 'user', self.store.team_ids_of(name), team_roles=self.store.team_roles_of(name))

    def share(self, visibility='public', hidden=False):
        meta = self.store.meta('alpha')
        self.store.save_meta(type(meta)('alpha', meta.owner, visibility, frozenset(), hidden, None))

    def call(self, handler, who, body=None, query=None, **params):
        params.setdefault('name', 'alpha')
        data = json.dumps(body).encode() if body is not None else b''
        response = handler(Request('GET', '/', query or {}, data, params, principal=who))
        return json.loads(response.body) if response.body else None, response.status

    def status(self, handler, who, *args, **kwargs):
        with self.assertRaises(AppError) as caught:
            self.call(handler, who, *args, **kwargs)
        return caught.exception.status

    def open_issue(self, who=None, **extra):
        body, status = self.call(self.handlers.create, who or self.alice, {'title': 'Crash', 'body': '# raw *md*', **extra})
        self.assertEqual(status, 201)
        return body

    # -- creation and numbering ------------------------------------------------
    def test_create_numbers_per_sigil_and_stores_markdown_raw(self):
        self.share()
        first = self.open_issue(self.bob, labels=['Bug', 'bug', 'ui'])
        self.assertEqual((first['number'], first['author'], first['state']), (1, 'bob', 'open'))
        self.assertEqual((first['body'], first['labels']), ('# raw *md*', ['Bug', 'ui']))
        self.assertEqual(self.open_issue(self.bob)['number'], 2)
        self.repo.create('beta')
        self.access.created(self.alice, 'beta')
        body, _ = self.call(self.handlers.create, self.alice, {'title': 'x'}, name='beta')
        self.assertEqual(body['number'], 1)

    def test_validation(self):
        bad = [{}, {'title': '  '}, {'title': 'x' * 201}, {'title': 'x', 'body': 'y' * 20001}, {'title': 'x', 'body': 5},
               {'title': 'x', 'labels': 'bug'}, {'title': 'x', 'labels': ['a'] * 1 + ['b', 'c', 'd', 'e', 'f']},
               {'title': 'x', 'labels': ['l' * 31]}]
        for body in bad:
            self.assertEqual(self.status(self.handlers.create, self.alice, body), 422, body)
        self.call(self.handlers.create, self.alice, {'title': 'x' * 200, 'body': 'y' * 20000})
        issue = self.open_issue()
        self.assertEqual(self.status(self.handlers.add_comment, self.alice, {'body': ''}, n='1'), 422)
        self.assertEqual(self.status(self.handlers.add_comment, self.alice, {'body': 'c' * 10001}, n='1'), 422)
        self.assertEqual(self.status(self.handlers.update, self.alice, {}, n=str(issue['number'])), 422)
        self.assertEqual(self.status(self.handlers.update, self.alice, {'state': 'x'}, n='1'), 422)
        self.assertEqual(self.status(self.handlers.list, self.alice, query={'state': 'x'}), 422)

    # -- visibility -------------------------------------------------------------
    def test_invisible_sigil_does_not_leak(self):
        self.open_issue()
        for who in (self.bob, self.anon):  # private sigil
            self.assertEqual(self.status(self.handlers.list, who), 404)
            self.assertEqual(self.status(self.handlers.create, who, {'title': 'x'}), 404)
            self.assertEqual(self.status(self.handlers.get, who, n='1'), 404)
            self.assertEqual(self.status(self.handlers.count, who), 404)
        self.assertEqual(self.status(self.handlers.list, self.bob, name='nope'), 404)
        self.assertEqual(self.call(self.handlers.list, self.admin)[0]['total'], 1)

    def test_public_readable_by_anonymous_writes_need_sign_in(self):
        self.share()
        self.open_issue()
        self.assertEqual(self.call(self.handlers.list, self.anon)[0]['total'], 1)
        self.assertNotIn('body', self.call(self.handlers.list, self.anon)[0]['items'][0])
        self.assertEqual(self.call(self.handlers.get, self.anon, n='1')[0]['permissions'],
                         {'comment': False, 'edit': False, 'state': False, 'delete': False})
        self.assertEqual(self.status(self.handlers.create, self.anon, {'title': 'x'}), 401)
        self.assertEqual(self.status(self.handlers.add_comment, self.anon, {'body': 'x'}, n='1'), 401)
        self.assertEqual(self.status(self.handlers.update, self.anon, {'state': 'closed'}, n='1'), 401)
        self.assertEqual(self.status(self.handlers.get, self.anon, n='9'), 404)
        self.assertEqual(self.status(self.handlers.get, self.anon, n='x'), 404)

    def test_disabled_without_accounts(self):
        handlers = IssueHandlers(AccessControl(None), self.repo)
        for handler in (handlers.list, handlers.list_all, handlers.create, handlers.count):
            self.assertEqual(self.status(handler, LOCAL), 404)
        auth = AuthService(None)
        me = AuthHandlers(auth, AccessControl(None))._me(Request('GET', '/', {}, principal=LOCAL))
        self.assertIs(me['issues'], False)
        self.assertIs(AuthHandlers(self.auth, self.access)._me(Request('GET', '/', {}, principal=self.bob))['issues'], True)

    # -- state, edits, comments -------------------------------------------------
    def test_state_and_edit_rights(self):
        self.share()
        self.open_issue(self.bob)
        n = {'n': '1'}
        self.assertEqual(self.status(self.handlers.update, self.carol, {'state': 'closed'}, **n), 403)
        self.assertEqual(self.status(self.handlers.update, self.carol, {'title': 'x'}, **n), 403)
        self.assertEqual(self.call(self.handlers.update, self.bob, {'state': 'closed', 'labels': ['x']}, **n)[0]['state'], 'closed')
        self.assertEqual(self.call(self.handlers.update, self.alice, {'state': 'open'}, **n)[0]['state'], 'open')  # owner can edit
        self.assertEqual(self.call(self.handlers.update, self.alice, {'title': 'T'}, **n)[0]['title'], 'T')  # and manage
        self.assertEqual(self.call(self.handlers.update, self.bob, {'body': 'b'}, **n)[0]['body'], 'b')

    def test_delete_permission_matches_delete_rule(self):
        self.share()
        self.open_issue(self.bob)
        permission = lambda who: self.call(self.handlers.get, who, n='1')[0]['permissions']['delete']  # noqa: E731
        self.assertEqual([permission(who) for who in (self.bob, self.alice, self.admin, self.carol, self.anon)],
                         [True, True, True, False, False])
        self.assertEqual(self.status(self.handlers.delete, self.carol, n='1'), 403)

    def test_team_member_can_close_but_not_edit_text(self):
        team = self.store.add_team('crew', 'alice')
        self.store.set_member(team, 'carol', 'member')
        meta = self.store.meta('alpha')
        self.store.save_meta(type(meta)('alpha', 'alice', 'team', frozenset({team})))
        carol = self.who('carol')
        self.open_issue(self.alice)
        self.assertEqual(self.call(self.handlers.update, carol, {'state': 'closed'}, n='1')[0]['state'], 'closed')
        self.assertEqual(self.status(self.handlers.update, carol, {'title': 'x'}, n='1'), 403)

    def test_comments_permissions(self):
        self.share()
        self.open_issue(self.bob)
        issue, _ = self.call(self.handlers.add_comment, self.carol, {'body': 'hi'}, n='1')
        cid = str(issue['comments'][0]['id'])
        self.assertEqual((issue['comments'][0]['author'], issue['comments'][0]['can_edit']), ('carol', True))
        ids = {'n': '1', 'cid': cid}
        self.assertEqual(self.status(self.handlers.edit_comment, self.anon, {'body': 'x'}, **ids), 401)
        self.assertEqual(self.status(self.handlers.edit_comment, self.who('dave'), {'body': 'x'}, **ids), 403)
        self.assertEqual(self.status(self.handlers.delete_comment, self.who('dave'), **ids), 403)
        self.assertEqual(self.call(self.handlers.edit_comment, self.carol, {'body': 'mine'}, **ids)[0]['comments'][0]['body'], 'mine')
        self.assertEqual(self.call(self.handlers.edit_comment, self.bob, {'body': 'issue author'}, **ids)[0]['comments'][0]['body'], 'issue author')
        self.assertEqual(self.call(self.handlers.edit_comment, self.alice, {'body': 'admin'}, **ids)[0]['comments'][0]['body'], 'admin')
        self.assertEqual(self.status(self.handlers.edit_comment, self.carol, {'body': ''}, **ids), 422)
        self.assertEqual(self.status(self.handlers.edit_comment, self.carol, {'body': 'x'}, n='1', cid='999'), 404)
        self.assertEqual(self.call(self.handlers.delete_comment, self.carol, **ids)[0]['comments'], [])

    # -- lists, search, counts ------------------------------------------------------
    def fill(self):
        self.share()
        self.open_issue(self.bob, labels=['bug'])
        self.call(self.handlers.create, self.carol, {'title': 'Slow export', 'body': 'takes ages', 'labels': ['perf']})
        self.call(self.handlers.update, self.carol, {'state': 'closed'}, n='2')

    def test_filter_search_page_and_counts(self):
        self.fill()
        listing = lambda **q: self.call(self.handlers.list, self.anon, query=q)[0]  # noqa: E731
        self.assertEqual([i['number'] for i in listing()['items']], [2, 1])  # newest update first
        self.assertEqual(listing()['counts'], {'open': 1, 'closed': 1})
        self.assertEqual([i['number'] for i in listing(state='closed')['items']], [2])
        self.assertEqual(listing(state='closed')['counts'], {'open': 1, 'closed': 1})
        self.assertEqual([i['number'] for i in listing(q='export')['items']], [2])
        self.assertEqual([i['number'] for i in listing(q='ages')['items']], [2])
        self.assertEqual([i['number'] for i in listing(label='BUG')['items']], [1])
        paged = listing(per_page='1', page='9')
        self.assertEqual((paged['page'], paged['pages'], paged['total'], len(paged['items'])), (2, 2, 2, 1))
        self.assertEqual(self.call(self.handlers.count, self.anon)[0], {'open': 1, 'closed': 1})

    def test_global_list_scope_and_visibility(self):
        self.fill()
        self.repo.create('secret')
        self.access.created(self.alice, 'secret')
        self.call(self.handlers.create, self.alice, {'title': 'hidden one'}, name='secret')
        everything = lambda who, **q: self.call(self.handlers.list_all, who, query=q)[0]  # noqa: E731
        self.assertEqual(everything(self.bob)['total'], 2)  # secret is private to alice
        self.assertEqual(everything(self.alice)['total'], 3)
        self.assertEqual(everything(self.bob, scope='mine')['total'], 1)
        self.assertEqual(everything(self.bob, q='hidden')['total'], 0)
        self.assertEqual({i['sigil'] for i in everything(self.alice)['items']}, {'alpha', 'secret'})
        self.assertEqual(self.status(self.handlers.list_all, self.anon, query={'scope': 'mine'}), 401)
        self.assertEqual(self.status(self.handlers.list_all, self.bob, query={'scope': 'x'}), 422)
        self.share(hidden=True)  # hidden sigils are not listed for others
        self.assertEqual(everything(self.bob)['total'], 0)
        self.assertEqual(everything(self.admin)['total'], 3)

    def test_open_count_in_search_items(self):
        from sigil_ui.web.handlers.sigil_handlers import SigilHandlers
        self.fill()
        handlers = SigilHandlers(self.repo, self.access)
        body, _ = self.call(handlers.search, self.bob, query={'scope': 'all'})
        self.assertEqual([(s['name'], s['open_issues']) for s in body['items']], [('alpha', 1)])

    # -- sigil lifecycle ----------------------------------------------------------------
    def test_rename_and_delete_follow_the_sigil(self):
        self.open_issue()
        self.call(self.handlers.add_comment, self.alice, {'body': 'c'}, n='1')
        self.store.rename_meta('alpha', 'gamma')
        self.assertEqual(self.store.issue('gamma', 1)['comments'][0]['body'], 'c')
        self.assertIsNone(self.store.issue('alpha', 1))
        self.store.delete_meta('gamma')
        self.assertEqual(self.store.issues(), [])
        self.assertIsNone(self.store.comment('gamma', 1, 1))

    # -- delete and numbering -----------------------------------------------------------
    def test_delete_rights_and_cascade(self):
        self.share()
        self.open_issue(self.bob)
        self.call(self.handlers.add_comment, self.carol, {'body': 'hi'}, n='1')
        self.assertEqual(self.status(self.handlers.delete, self.anon, n='1'), 401)
        self.assertEqual(self.status(self.handlers.delete, self.who('dave'), n='1'), 403)
        self.assertEqual(self.status(self.handlers.delete, self.carol, n='1'), 403)  # commenter, not author
        self.assertEqual(self.status(self.handlers.delete, self.bob, n='9'), 404)
        self.assertEqual(self.call(self.handlers.delete, self.bob, n='1'), ({'ok': True}, 200))
        self.assertIsNone(self.store.issue('alpha', 1))
        self.assertEqual(self.store.state_counts('alpha'), {'open': 0, 'closed': 0})
        self.assertIsNone(self.store.comment('alpha', 1, 1))  # its comment went with it

    def test_owner_and_site_admin_can_delete(self):
        self.share()
        self.open_issue(self.bob)
        self.open_issue(self.bob)
        self.assertEqual(self.call(self.handlers.delete, self.alice, n='1')[0], {'ok': True})
        self.assertEqual(self.call(self.handlers.delete, self.admin, n='2')[0], {'ok': True})
        self.assertEqual(self.call(self.handlers.list, self.anon)[0]['total'], 0)

    def test_numbers_are_never_reused(self):
        self.share()
        self.open_issue(self.bob)
        self.open_issue(self.bob)  # #2
        self.call(self.handlers.delete, self.bob, n='2')
        self.assertEqual(self.open_issue(self.bob)['number'], 3)
        self.call(self.handlers.delete, self.bob, n='3')
        self.assertEqual(self.open_issue(self.bob)['number'], 4)

    # -- assignees ----------------------------------------------------------------------
    def test_assignees_rights_visibility_and_limits(self):
        self.share()
        self.open_issue(self.bob)
        n = {'n': '1'}
        self.assertEqual(self.call(self.handlers.update, self.bob, {'assignees': ['carol']}, **n)[0]['assignees'], ['carol'])
        self.assertEqual(self.status(self.handlers.update, self.carol, {'assignees': []}, **n), 403)
        self.assertEqual(self.status(self.handlers.update, self.alice, {'assignees': ['zed']}, **n), 422)  # no such account
        for name in ('erin', 'frank'):
            self.auth.create_user(name, 'correct horse')
        self.assertEqual(self.status(self.handlers.update, self.alice,
                                     {'assignees': ['alice', 'bob', 'carol', 'dave', 'erin', 'frank']}, **n), 422)
        self.share('private')  # bob can no longer view the sigil, so he cannot be assigned
        self.assertEqual(self.status(self.handlers.update, self.alice, {'assignees': ['bob']}, **n), 422)

    def test_assignee_filters(self):
        self.share()
        self.open_issue(self.bob)
        self.open_issue(self.bob)
        self.call(self.handlers.update, self.bob, {'assignees': ['carol']}, n='1')
        numbers = lambda body: [i['number'] for i in body['items']]  # noqa: E731
        self.assertEqual(numbers(self.call(self.handlers.list, self.anon, query={'assignee': 'carol'})[0]), [1])
        self.assertEqual(numbers(self.call(self.handlers.list, self.carol, query={'assignee': 'me'})[0]), [1])
        self.assertEqual(numbers(self.call(self.handlers.list_all, self.carol, query={'assignee': 'carol'})[0]), [1])
        self.assertEqual(self.status(self.handlers.list, self.anon, query={'assignee': 'me'}), 401)

    def test_assignable_autocomplete(self):
        self.share()
        self.open_issue(self.bob)
        names = lambda who, q='': self.call(self.handlers.assignable, who, query={'q': q})[0]  # noqa: E731
        self.assertEqual(self.status(self.handlers.assignable, self.anon), 401)
        self.assertEqual(names(self.carol), ['alice', 'bob'])  # owner can edit, bob has participated
        self.assertEqual(names(self.carol, 'B'), ['bob'])  # case-insensitive prefix
        self.assertEqual(names(self.alice, 'z'), [])

    # -- labels -------------------------------------------------------------------------
    def test_label_catalogue_colours_rename_delete(self):
        self.share()
        labels = LabelHandlers(self.access, self.repo)
        self.open_issue(self.bob, labels=['Bug', 'ui'])
        listed, _ = self.call(labels.list_labels, self.anon)
        self.assertEqual([(x['name'], x['color'], x['count_open']) for x in listed],
                         [('Bug', default_label_color('Bug'), 1), ('ui', default_label_color('ui'), 1)])
        self.assertEqual({x['can_edit'] for x in listed}, {False})
        self.assertEqual({x['can_edit'] for x in self.call(labels.list_labels, self.bob)[0]}, {False})
        self.assertEqual({x['can_edit'] for x in self.call(labels.list_labels, self.alice)[0]}, {True})
        self.assertEqual(self.status(labels.put_label, self.bob, {'color': '#AABBCC'}, label='bug'), 403)
        self.assertEqual(self.status(labels.put_label, self.alice, {'color': 'red'}, label='bug'), 422)
        self.assertEqual(self.status(labels.put_label, self.alice, {'description': 'x' * 101}, label='bug'), 422)
        put, status = self.call(labels.put_label, self.alice, {'color': '#AABBCC', 'description': 'Broken'}, label='bug')
        self.assertEqual((status, put), (200, {'name': 'bug', 'color': '#aabbcc', 'description': 'Broken', 'count_open': 1,
                                               'can_edit': True}))
        detail = self.call(self.handlers.get, self.anon, n='1')[0]
        self.assertEqual(detail['label_colors'], {'Bug': '#aabbcc', 'ui': default_label_color('ui')})
        item = self.call(self.handlers.list, self.anon)[0]['items'][0]
        self.assertEqual(item['label_colors'], detail['label_colors'])
        self.assertEqual(self.call(labels.rename_label, self.alice, {'name': 'defect'}, label='bug')[0]['color'], '#aabbcc')
        self.assertEqual(self.call(self.handlers.get, self.anon, n='1')[0]['labels'], ['defect', 'ui'])
        self.assertEqual(self.status(labels.rename_label, self.alice, {'name': 'ui'}, label='defect'), 409)
        self.assertEqual(self.status(labels.rename_label, self.alice, {'name': 'x'}, label='nope'), 404)
        self.assertEqual(self.call(labels.delete_label, self.alice, label='defect')[0], {'ok': True})
        self.assertEqual(self.call(self.handlers.get, self.anon, n='1')[0]['labels'], ['ui'])
        self.assertEqual(self.status(labels.delete_label, self.alice, label='defect'), 404)

    def test_label_catalogue_follows_sigil_rename_and_delete(self):
        self.share()
        labels = LabelHandlers(self.access, self.repo)
        self.call(labels.put_label, self.alice, {'color': '#112233'}, label='bug')
        self.store.rename_meta('alpha', 'gamma')
        self.assertEqual(set(self.store.label_catalog('gamma')), {'bug'})
        self.assertEqual(self.store.label_catalog('alpha'), {})
        self.store.delete_meta('gamma')
        self.assertEqual(self.store.label_catalog('gamma'), {})

    # -- sql paging -------------------------------------------------------------------
    def test_title_matches_rank_first(self):
        self.share()
        self.call(self.handlers.create, self.bob, {'title': 'other', 'body': 'export is slow'})  # #1, body match
        self.call(self.handlers.create, self.bob, {'title': 'Export crash'})  # #2, title match, older update
        found = self.call(self.handlers.list, self.anon, query={'q': 'export'})[0]
        self.assertEqual([i['number'] for i in found['items']], [2, 1])
        self.call(self.handlers.add_comment, self.bob, {'body': 'bump'}, n='1')  # #1 now updated last
        self.assertEqual([i['number'] for i in self.call(self.handlers.list, self.anon, query={'q': 'export'})[0]['items']], [2, 1])

    def test_like_wildcards_are_literal(self):
        self.share()
        self.call(self.handlers.create, self.bob, {'title': '100% done'})
        self.call(self.handlers.create, self.bob, {'title': 'ten x done'})
        self.assertEqual(self.call(self.handlers.list, self.anon, query={'q': '%'})[0]['total'], 1)
        self.assertEqual(self.call(self.handlers.list, self.anon, query={'q': '_'})[0]['total'], 0)


if __name__ == '__main__':
    unittest.main()
