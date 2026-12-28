"""Load test for the sigil-ui JSON API. Run from the repo root:

    locust -f loadtests/locustfile.py --headless -u 10 -r 5 -t 20s --host http://localhost:8125

Needs accounts on (login is POST /api/auth/login). Credentials: LOAD_USER / LOAD_PASSWORD
(default admin / change-me-please). Read tasks are ~80% of the weight, light writes ~20%.
No deletes, no password or account changes, no admin routes.
"""

import os
import random

from locust import HttpUser, between, task

USER = os.getenv('LOAD_USER', 'admin')
PASSWORD = os.getenv('LOAD_PASSWORD', 'change-me-please')
SEARCH_TERMS = ['a', 'e', 'test', 'graph', 'node']
# 404/403 are expected when a sigil listed a moment ago was renamed, deleted or hidden.
DISCOVERED = (200, 403, 404)


class SigilUser(HttpUser):
    wait_time = between(0.5, 2)

    def on_start(self):
        self._call('POST', '/api/auth/login', '/api/auth/login', json={'username': USER, 'password': PASSWORD})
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
