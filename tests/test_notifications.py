"""Mentions and notifications. Run with:  py -m unittest discover -s tests"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui.auth.access import AccessControl  # noqa: E402
from sigil_ui.auth.mentions import parse_mentions  # noqa: E402
from sigil_ui.auth.models import Principal, SigilMeta  # noqa: E402
from sigil_ui.auth.service import AuthService  # noqa: E402
from sigil_ui.auth.store import AuthStore  # noqa: E402
from sigil_ui.errors import AppError  # noqa: E402
from sigil_ui.repository import Repository  # noqa: E402
from sigil_ui.store.fs_store import FsStore  # noqa: E402
from sigil_ui.web.handlers.issue_handlers import IssueHandlers  # noqa: E402
from sigil_ui.web.handlers.notification_handlers import NotificationHandlers  # noqa: E402
from sigil_ui.web.http import Request  # noqa: E402


class MentionParsingTest(unittest.TestCase):
    def test_edge_cases(self):
        cases = {
            'hi @bob': ['bob'],
            'mail a@b.com or @b.com': ['b.com'],  # a@b.com is an address; only the standalone form names an account
            'x@bob and a@b.com': [],
            '@bob, and @carol.': ['bob', 'carol'],  # trailing punctuation is not part of the name
            '@bob @bob @carol @bob': ['bob', 'carol'],  # duplicates once, in order of first mention
            '(@bob) "@carol"': ['bob', 'carol'],
            '@ann.smith and @dev-ops_1': ['ann.smith', 'dev-ops_1'],
            '`@bob` inline code': [],
            '```\n@bob\n```\nthen @carol': ['carol'],
            '~~~\n@bob\n~~~': [],
            '@@bob': [],
            '@ alone and @': [],
        }
        for text, expected in cases.items():
            self.assertEqual(parse_mentions(text), expected, text)


class NotificationTest(unittest.TestCase):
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
        self.issues = IssueHandlers(self.access, self.repo)
        self.notes = NotificationHandlers(self.access)
        self.repo.create('alpha')
        self.store.save_meta(SigilMeta('alpha', 'alice', 'public'))

    def who(self, name):
        return Principal(name, 'user', self.store.team_ids_of(name), session=f'session-{name}',
                         team_roles=self.store.team_roles_of(name))

    def call(self, handler, who, body=None, query=None, **params):
        params.setdefault('name', 'alpha')
        data = json.dumps(body).encode() if body is not None else b''
        response = handler(Request('GET', '/', query or {}, data, params, principal=who))
        return json.loads(response.body) if response.body else None, response.status

    def open_issue(self, who, body='', **extra):
        return self.call(self.issues.create, self.who(who), {'title': 'Crash', 'body': body, **extra})[0]['number']

    def inbox(self, who, **query):
        return self.call(self.notes.list, self.who(who), query=query)[0]

    def kinds(self, who):
        return sorted((i['kind'], i['number']) for i in self.inbox(who)['items'])

    def unread(self, who):
        return self.call(self.notes.count, self.who(who))[0]['unread']

    # -- generation -----------------------------------------------------------------------
    def test_mentions_in_body_reach_viewers_only(self):
        self.store.save_meta(SigilMeta('alpha', 'alice', 'private'))
        self.open_issue('alice', body='ping @bob and @carol')
        self.assertEqual(self.inbox('bob')['total'], 0)  # cannot view a private sigil
        self.store.save_meta(SigilMeta('alpha', 'alice', 'team'))
        self.assertEqual(self.inbox('bob')['total'], 0)
        self.store.save_meta(SigilMeta('alpha', 'alice', 'public'))
        self.open_issue('carol', body='ping @bob, @dave and @nobody and @carol')
        self.assertEqual(self.kinds('bob'), [('mention', 2)])
        self.assertEqual(self.kinds('dave'), [('mention', 2)])
        self.assertEqual(self.kinds('carol'), [])  # no self-notify

    def test_comment_notifies_participants_not_the_actor(self):
        self.open_issue('alice')
        self.call(self.issues.add_comment, self.who('bob'), {'body': 'me too'}, n='1')
        self.assertEqual(self.kinds('alice'), [('comment', 1)])
        self.assertEqual(self.kinds('bob'), [])
        self.call(self.issues.add_comment, self.who('carol'), {'body': 'and me'}, n='1')
        self.assertEqual(self.kinds('alice'), [('comment', 1), ('comment', 1)])
        self.assertEqual(self.kinds('bob'), [('comment', 1)])  # he commented earlier
        self.assertEqual(self.kinds('carol'), [])

    def test_mention_in_comment_and_precedence(self):
        self.open_issue('alice')
        self.call(self.issues.update, self.who('alice'), {'assignees': ['dave']}, n='1')
        self.call(self.issues.add_comment, self.who('bob'), {'body': 'cc @dave'}, n='1')
        self.assertEqual(self.kinds('dave'), [('assigned', 1), ('mention', 1)])  # mention beats 'comment' for one event
        self.assertEqual(self.kinds('alice'), [('comment', 1)])

    def test_assigned_and_state_notifications(self):
        self.open_issue('carol')
        self.call(self.issues.update, self.who('carol'), {'assignees': ['bob']}, n='1')
        self.assertEqual(self.kinds('bob'), [('assigned', 1)])
        self.assertEqual(self.call(self.issues.update, self.who('carol'), {'state': 'closed'}, n='1')[1], 200)
        self.assertEqual(self.kinds('bob'), [('assigned', 1), ('state', 1)])
        self.assertEqual(self.inbox('bob')['items'][0]['excerpt'], '')  # state changes carry no text
        self.assertEqual(self.kinds('carol'), [])  # the actor is not notified about their own change

    def test_edit_notifies_only_new_mentions(self):
        self.open_issue('carol', body='hi @bob')
        self.call(self.issues.update, self.who('alice'), {'body': 'hi @bob and @dave'}, n='1')
        self.assertEqual(self.kinds('bob'), [('mention', 1)])
        self.assertEqual(self.kinds('dave'), [('mention', 1)])

    def test_no_self_notify_and_no_duplicates_from_one_event(self):
        self.open_issue('alice', body='@alice @alice', assignees=['alice'])
        self.assertEqual(self.kinds('alice'), [('assigned', 1)])
        self.open_issue('carol', body='@bob', assignees=['bob', 'bob'])
        self.assertEqual(self.kinds('bob'), [('mention', 2)])

    def test_excerpt_is_the_first_120_characters(self):
        self.open_issue('carol', body='x' * 300 + ' @bob')
        self.assertEqual(len(self.inbox('bob')['items'][0]['excerpt']), 120)
        self.assertEqual(self.inbox('bob')['items'][0]['title'], 'Crash')

    # -- reading and marking ----------------------------------------------------------------
    def test_list_count_pages_and_shape(self):
        for _ in range(3):
            self.open_issue('carol', body='@bob')
        page = self.inbox('bob', per_page='2')
        self.assertEqual(set(page), {'items', 'total', 'pages', 'page', 'unread'})
        self.assertEqual((page['total'], page['pages'], page['page'], page['unread'], len(page['items'])), (3, 2, 1, 3, 2))
        self.assertEqual(set(page['items'][0]), {'id', 'kind', 'sigil', 'number', 'actor', 'title', 'excerpt', 'created', 'read'})
        self.assertEqual(self.inbox('bob', per_page='2', page='9')['page'], 2)
        self.assertEqual(self.unread('bob'), 3)

    def test_mark_read_by_id_all_and_rights(self):
        self.open_issue('carol', body='@bob @dave')
        bob_ids = [i['id'] for i in self.inbox('bob')['items']]
        handler = next(h for m, p, h in self.notes.routes() if p == '/api/notifications/read')
        body, _ = self.call(handler, self.who('dave'), {'ids': bob_ids})  # dave cannot mark bob's
        self.assertEqual(body['unread'], 1)
        self.assertEqual(self.unread('bob'), 1)
        self.assertEqual(self.call(handler, self.who('bob'), {'ids': bob_ids})[0]['unread'], 0)
        self.assertEqual(self.inbox('bob', unread='1')['total'], 0)
        self.assertEqual(self.call(handler, self.who('dave'), {'all': True})[0]['unread'], 0)
        for bad in ({}, {'ids': 'x'}, {'ids': [True]}, ['x']):
            with self.assertRaises(AppError) as caught:
                self.call(handler, self.who('bob'), bad)
            self.assertEqual(caught.exception.status, 422, bad)

    def test_session_cookie_required(self):
        route = {p: h for m, p, h in self.notes.routes()}
        for path in ('/api/notifications', '/api/notifications/count'):
            with self.assertRaises(AppError) as caught:  # anonymous
                route[path](Request('GET', path, {}, principal=Principal()))
            self.assertEqual(caught.exception.status, 401)
            with self.assertRaises(AppError) as caught:  # a basic-auth principal is not a session
                route[path](Request('GET', path, {}, principal=Principal('bob', 'user')))
            self.assertEqual(caught.exception.status, 401)

    def test_accounts_off_answers_404(self):
        handler = next(h for m, p, h in NotificationHandlers(AccessControl(None)).routes() if p == '/api/notifications/count')
        with self.assertRaises(AppError) as caught:
            handler(Request('GET', '/', {}, principal=Principal('bob', 'user', session='s')))
        self.assertEqual(caught.exception.status, 404)

    def test_hidden_sigil_notifications_are_filtered_until_viewable_again(self):
        self.open_issue('carol', body='@bob')
        self.store.save_meta(SigilMeta('alpha', 'alice', 'private'))
        self.assertEqual((self.inbox('bob')['total'], self.unread('bob')), (0, 0))
        self.store.save_meta(SigilMeta('alpha', 'alice', 'public'))
        self.assertEqual(self.unread('bob'), 1)

    # -- lifecycle -----------------------------------------------------------------------------
    def test_rename_moves_and_delete_removes(self):
        self.open_issue('carol', body='@bob')
        self.open_issue('carol', body='@bob')
        self.store.rename_meta('alpha', 'gamma')
        self.assertEqual([i['sigil'] for i in self.inbox('bob')['items']], ['gamma', 'gamma'])
        self.store.delete_issue('gamma', 2)  # issue 2's notification goes with it
        self.assertEqual([(i['sigil'], i['number']) for i in self.inbox('bob')['items']], [('gamma', 1)])
        self.store.delete_meta('gamma')
        self.assertEqual(self.inbox('bob')['total'], 0)
        self.assertEqual(self.store.notified_sigils('bob'), [])

    def test_deleting_a_user_drops_their_notifications(self):
        self.open_issue('carol', body='@bob')
        self.store.delete_user('bob')
        self.assertEqual(self.store.notified_sigils('bob'), [])


if __name__ == '__main__':
    unittest.main()
