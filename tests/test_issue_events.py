"""Issue timeline events (state changes) and resolutions (closed as resolved). Run with:  python3 -B -m unittest discover -s tests"""

import json
import sqlite3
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
from sigil_ui.web.handlers.issue_handlers import IssueHandlers  # noqa: E402
from sigil_ui.web.http import Request  # noqa: E402


class IssueEventTest(unittest.TestCase):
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
        self.alice, self.bob, self.carol, self.dave = (self.who(n) for n in ('alice', 'bob', 'carol', 'dave'))
        self.anon = Principal()
        self.repo.create('alpha')
        self.access.created(self.alice, 'alpha')  # private: only alice (owner) can see it until share()

    def who(self, name):
        return Principal(name, 'user', self.store.team_ids_of(name), team_roles=self.store.team_roles_of(name))

    def share(self):
        meta = self.store.meta('alpha')
        self.store.save_meta(type(meta)('alpha', meta.owner, 'public', frozenset(), False, None))

    def call(self, handler, who, body=None, query=None, **params):
        params.setdefault('name', 'alpha')
        data = json.dumps(body).encode() if body is not None else b''
        response = handler(Request('GET', '/', query or {}, data, params, principal=who))
        return json.loads(response.body) if response.body else None, response.status

    def status(self, handler, who, *args, **kwargs):
        with self.assertRaises(AppError) as caught:
            self.call(handler, who, *args, **kwargs)
        return caught.exception.status

    def open_issue(self, who):
        return self.call(self.handlers.create, who, {'title': 'Crash'})[0]

    def change(self, who, number='1', **state):
        return self.call(self.handlers.update, who, state, n=number)[0]

    def timeline(self, number='1'):
        """(kind, resolution, author) of every thread entry, oldest first."""
        return [(c['kind'], c['resolution'], c['author']) for c in self.call(self.handlers.get, self.anon, n=number)[0]['comments']]

    # -- events ----------------------------------------------------------------------
    def test_close_resolve_reopen_leave_events_in_thread_order(self):
        self.share()
        self.open_issue(self.bob)
        self.change(self.alice, state='closed')
        self.change(self.alice, state='closed', resolution='resolved')
        self.change(self.alice, state='open')
        self.call(self.handlers.add_comment, self.carol, {'body': 'thanks'}, n='1')
        self.assertEqual(self.timeline(), [('closed', '', 'alice'), ('closed', 'resolved', 'alice'), ('open', '', 'alice'),
                                           ('comment', '', 'carol')])
        self.assertEqual(self.call(self.handlers.get, self.anon, n='1')[0]['comments'][0]['body'], '')

    def test_no_event_when_the_state_does_not_change(self):
        self.share()
        self.open_issue(self.bob)
        self.change(self.alice, title='Crash again')
        self.change(self.alice, state='open')
        self.assertEqual(self.timeline(), [])

    def test_events_are_not_comments_and_not_editable(self):
        self.share()
        self.open_issue(self.bob)
        self.change(self.bob, state='closed')
        event_id = self.call(self.handlers.get, self.anon, n='1')[0]['comments'][0]['id']
        self.assertEqual(self.status(self.handlers.edit_comment, self.bob, {'body': 'x'}, n='1', cid=str(event_id)), 404)
        self.assertEqual(self.status(self.handlers.delete_comment, self.alice, n='1', cid=str(event_id)), 404)
        body, _ = self.call(self.handlers.get, self.alice, n='1')
        self.assertEqual([(c['can_edit'], c['can_delete']) for c in body['comments']], [(False, False)])
        listing = self.call(self.handlers.list, self.anon, query={'state': 'closed'})[0]
        self.assertEqual(listing['items'][0]['comments'], 0)  # the count has no events

    def test_state_change_notifies_author_and_assignees_as_before(self):
        self.share()
        self.open_issue(self.bob)
        self.change(self.alice, state='closed', resolution='resolved')
        self.change(self.alice, state='open')
        kinds = lambda user: [i['kind'] for i in self.store.notification_page(user, ['alpha'], False, 1, 20)['items']]  # noqa: E731
        self.assertEqual(kinds('bob'), ['state', 'state'])
        self.assertEqual(kinds('alice'), [])

    # -- resolution ---------------------------------------------------------------------
    def test_resolved_is_a_closed_issue_with_a_resolution(self):
        self.share()
        self.open_issue(self.bob)
        self.open_issue(self.bob)
        closed = self.change(self.alice, number='2', state='closed', resolution='resolved')
        self.assertEqual((closed['state'], closed['resolution']), ('closed', 'resolved'))
        self.assertEqual(self.store.issue_counts(['alpha']), {'alpha': 1})
        self.assertEqual(self.call(self.handlers.count, self.anon)[0], {'open': 1, 'closed': 1})
        self.assertEqual([i['number'] for i in self.call(self.handlers.list, self.anon, query={'state': 'open'})[0]['items']], [1])
        listing = self.call(self.handlers.list, self.anon, query={'state': 'closed'})[0]
        self.assertEqual([(i['number'], i['resolution']) for i in listing['items']], [(2, 'resolved')])
        self.assertEqual((listing['total'], listing['counts']), (1, {'open': 1, 'closed': 1}))
        self.assertEqual(self.call(self.handlers.list, self.anon)[0]['total'], 2)  # no state filter: all

    def test_resolution_is_cleared_on_reopen_and_plain_close_has_none(self):
        self.share()
        self.open_issue(self.bob)
        self.assertEqual(self.change(self.alice, state='closed', resolution='resolved')['resolution'], 'resolved')
        self.assertEqual(self.change(self.alice, state='open')['resolution'], '')
        self.assertEqual(self.change(self.alice, state='closed')['resolution'], '')

    def test_global_list_filters_closed(self):
        self.share()
        self.open_issue(self.bob)
        self.change(self.alice, state='closed', resolution='resolved')
        listing = self.call(self.handlers.list_all, self.bob, query={'state': 'closed'})[0]
        self.assertEqual([(i['sigil'], i['number']) for i in listing['items']], [('alpha', 1)])
        self.assertEqual(self.call(self.handlers.list_all, self.bob, query={'state': 'open'})[0]['total'], 0)

    def test_state_and_resolution_are_validated(self):
        self.share()
        self.open_issue(self.bob)
        self.assertEqual(self.status(self.handlers.update, self.alice, {'state': 'resolved'}, n='1'), 422)
        self.assertEqual(self.status(self.handlers.update, self.alice, {'state': 'closed', 'resolution': 'done'}, n='1'), 422)
        self.assertEqual(self.status(self.handlers.update, self.alice, {'state': 'closed', 'resolution': None}, n='1'), 422)
        self.assertEqual(self.status(self.handlers.update, self.alice, {'state': 'open', 'resolution': 'resolved'}, n='1'), 422)
        self.assertEqual(self.status(self.handlers.update, self.alice, {'resolution': 'resolved'}, n='1'), 422)
        self.assertEqual(self.status(self.handlers.list, self.anon, query={'state': 'resolved'}), 422)
        self.assertEqual(self.store.issue('alpha', 1)['state'], 'open')

    # -- permissions ------------------------------------------------------------------
    def test_unviewable_sigil_answers_404_for_every_state_route(self):
        self.open_issue(self.alice)  # private sigil: bob cannot see it
        self.assertEqual(self.status(self.handlers.get, self.bob, n='1'), 404)
        self.assertEqual(self.status(self.handlers.update, self.bob, {'state': 'closed', 'resolution': 'resolved'}, n='1'), 404)
        self.assertEqual(self.status(self.handlers.update, self.dave, {'state': 'closed'}, n='1'), 404)
        self.assertEqual(self.status(self.handlers.list, self.anon), 404)
        self.assertEqual(self.status(self.handlers.count, self.bob), 404)
        self.assertEqual(self.store.issue('alpha', 1)['state'], 'open')

    def test_only_the_author_or_an_editor_changes_state(self):
        self.share()
        self.open_issue(self.bob)
        self.assertEqual(self.status(self.handlers.update, self.anon, {'state': 'closed'}, n='1'), 401)
        self.assertEqual(self.status(self.handlers.update, self.carol, {'state': 'closed', 'resolution': 'resolved'}, n='1'), 403)
        self.assertEqual(self.timeline(), [])

    # -- migration --------------------------------------------------------------------
    def test_database_from_before_events_gets_the_kind_column(self):
        self.share()
        self.open_issue(self.bob)
        self.call(self.handlers.add_comment, self.bob, {'body': 'hi'}, n='1')
        db = sqlite3.connect(self.dir / 'auth.sqlite')
        db.execute('alter table issue_comments drop column kind')
        db.commit()
        db.close()
        reopened = AuthStore(self.dir / 'auth.sqlite')
        self.assertEqual([(c['kind'], c['body']) for c in reopened.issue('alpha', 1)['comments']], [('comment', 'hi')])

    def test_rows_from_the_unreleased_resolved_state_become_closed_with_a_resolution(self):
        self.share()
        self.open_issue(self.bob)  # #1: closed as resolved in the old model
        self.open_issue(self.bob)  # #2: plainly closed, unaffected
        self.change(self.alice, number='1', state='closed')
        self.change(self.alice, number='2', state='closed')
        db = sqlite3.connect(self.dir / 'auth.sqlite')
        db.execute("update issues set state = 'resolved' where number = 1")
        db.execute("update issue_comments set kind = 'resolved' where number = 1")
        db.execute('alter table issues drop column resolution')
        db.execute('alter table issue_comments drop column resolution')
        db.commit()
        db.close()
        reopened = AuthStore(self.dir / 'auth.sqlite')
        first, second = reopened.issue('alpha', 1), reopened.issue('alpha', 2)
        self.assertEqual((first['state'], first['resolution']), ('closed', 'resolved'))
        self.assertEqual([(c['kind'], c['resolution']) for c in first['comments']], [('closed', 'resolved')])
        self.assertEqual((second['state'], second['resolution']), ('closed', ''))
        self.assertEqual([(c['kind'], c['resolution']) for c in second['comments']], [('closed', '')])


if __name__ == '__main__':
    unittest.main()
