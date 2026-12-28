"""Load test for the sigil-ui JSON API. Run from the repo root:

    locust -f loadtests/locustfile.py --headless -u 10 -r 5 -t 20s --host http://localhost:8125

Needs accounts on (login is POST /api/auth/login). Credentials: LOAD_USER / LOAD_PASSWORD
(default admin / change-me-please). Read tasks are ~80% of the weight, light writes ~20%.
No deletes, no password or account changes, no admin routes except the setup below.

LOAD_USERS=N (N >= 2): at test start the admin creates accounts lt1..ltN with LOAD_PASSWORD (existing ones are kept),
and each simulated user logs in as one of them round-robin. Mention tasks need N >= 2: a user comments
on a shared public sigil mentioning the next account, and that account must see the notification.
Setup runs in the process that fires test_start (local or --headless single process).
"""

import itertools
import os
import random

import requests
from locust import HttpUser, between, events, task

USER = os.getenv('LOAD_USER', 'admin')
PASSWORD = os.getenv('LOAD_PASSWORD', 'change-me-please')
LOAD_USERS = int(os.getenv('LOAD_USERS', '0'))
ACCOUNTS = [f'lt{i}' for i in range(1, LOAD_USERS + 1)]
MENTION_SIGIL = 'loadtest-mentions'
SEARCH_TERMS = ['a', 'e', 'test', 'graph', 'node']
# 404/403 are expected when a sigil listed a moment ago was renamed, deleted or hidden.
DISCOVERED = (200, 403, 404)

_spawned = itertools.count()  # simulated users started so far, for round-robin accounts
_mention_issue: list[int] = []  # number of the shared issue, set by setup_test


@events.test_start.add_listener
def setup_test(environment, **_):
    host = environment.host
    admin = requests.Session()
    admin.post(f'{host}/api/auth/login', json={'username': USER, 'password': PASSWORD}).raise_for_status()
    for name in ACCOUNTS:
        r = admin.post(f'{host}/api/admin/users', json={'name': name, 'password': PASSWORD})
        if r.status_code not in (201, 409):  # 409: already there from an earlier run
            r.raise_for_status()
    admin.post(f'{host}/api/sigils', json={'name': MENTION_SIGIL})  # 409 when it exists
    admin.put(f'{host}/api/sigils/{MENTION_SIGIL}/sharing', json={'visibility': 'public'}).raise_for_status()
    r = admin.post(f'{host}/api/sigils/{MENTION_SIGIL}/issues', json={'title': 'load test mentions'})
    r.raise_for_status()
    _mention_issue[:] = [r.json()['number']]


class SigilUser(HttpUser):
    wait_time = between(0.5, 2)

    def on_start(self):
        idx = next(_spawned)
        self.account = ACCOUNTS[idx % len(ACCOUNTS)] if ACCOUNTS else USER
        self._call('POST', '/api/auth/login', '/api/auth/login', json={'username': self.account, 'password': PASSWORD})
        self.peer = ACCOUNTS[(idx + 1) % len(ACCOUNTS)] if len(ACCOUNTS) >= 2 else None
        if self.peer:  # second session for the mentioned account, so its notifications can be read
            r = requests.post(f'{self.host}/api/auth/login', json={'username': self.peer, 'password': PASSWORD})
            r.raise_for_status()
            self.peer_cookies = dict(r.cookies)
        self.names: list[str] = []  # sigil names from the last list
        self.issues: list[tuple[str, int]] = []  # (sigil, number) this user opened
        self.list_sigils()

    def _call(self, method, path, name, ok=(200,), **kwargs):
        with self.client.request(method, path, name=name, catch_response=True, **kwargs) as r:
            if r.status_code in ok:
                r.success()
            else:
                r.failure(f'{r.status_code}')
        return r

    def _pick(self):
        return random.choice(self.names) if self.names else None

    @task(10)
    def list_sigils(self):
        r = self._call('GET', '/api/sigils', '/api/sigils')
        if r.status_code == 200:
            self.names = [s['name'] for s in r.json()]

    @task(8)
    def search(self):
        q = random.choice(SEARCH_TERMS)
        self._call('GET', f'/api/search?q={q}', '/api/search?q=[q]')

    @task(10)
    def open_sigil(self):
        name = self._pick()
        if name:
            self._call('GET', f'/api/sigils/{name}', '/api/sigils/[name]', ok=DISCOVERED)

    @task(4)
    def graph(self):
        self._call('GET', '/api/graph', '/api/graph')
        name = self._pick()
        if name:
            self._call('GET', f'/api/graph?focus={name}', '/api/graph?focus=[name]', ok=DISCOVERED)

    @task(5)
    def issues(self):
        self._call('GET', '/api/issues?scope=all-visible&per_page=20', '/api/issues')
        name = self._pick()
        if name:
            self._call('GET', f'/api/sigils/{name}/issues/count', '/api/sigils/[name]/issues/count', ok=DISCOVERED)

    @task(4)
    def notifications(self):
        self._call('GET', '/api/notifications/count', '/api/notifications/count')
        self._call('GET', '/api/notifications?per_page=20', '/api/notifications')

    @task(3)
    def me(self):
        self._call('GET', '/api/auth/me', '/api/auth/me')

    @task(3)
    def collections(self):
        self._call('GET', '/api/collections?limit=200', '/api/collections')

    @task(6)
    def create_issue(self):
        name = self._pick()
        if not name:
            return
        r = self._call('POST', f'/api/sigils/{name}/issues', '/api/sigils/[name]/issues',
                       ok=(201, 403, 404), json={'title': f'load test {random.randint(1, 10**9)}'})
        if r.status_code == 201:
            self.issues.append((name, r.json()['number']))

    @task(4)
    def comment(self):
        if not self.issues:
            return
        name, number = random.choice(self.issues)
        self._call('POST', f'/api/sigils/{name}/issues/{number}/comments',
                   '/api/sigils/[name]/issues/[n]/comments', ok=(201, 403, 404),
                   json={'body': 'load test comment'})

    @task(2)
    def mark_read(self):
        r = self._call('GET', '/api/notifications?unread=1&per_page=5', '/api/notifications?unread=1')
        ids = [n['id'] for n in r.json()['items']] if r.status_code == 200 else []
        if ids:
            self._call('POST', '/api/notifications/read', '/api/notifications/read', json={'ids': ids})

    @task(2)
    def mention(self):
        if not self.peer or not _mention_issue:
            return
        number = _mention_issue[0]
        self._call('POST', f'/api/sigils/{MENTION_SIGIL}/issues/{number}/comments',
                   '/api/sigils/[name]/issues/[n]/comments', ok=(201,),
                   json={'body': f'@{self.peer} load test mention'})
        with self.client.request('GET', '/api/notifications?unread=1&per_page=20', name='/api/notifications?unread=1 (peer)',
                                 cookies=self.peer_cookies, catch_response=True) as r:
            hit = [i for i in r.json()['items'] if i['kind'] == 'mention' and i['actor'] == self.account
                   and i['number'] == number] if r.status_code == 200 else []
            if hit:
                r.success()
            else:
                r.failure('mention not delivered')
        if hit:
            self._call('POST', '/api/notifications/read', '/api/notifications/read (peer)', cookies=self.peer_cookies,
                       json={'ids': [hit[0]['id']]})
