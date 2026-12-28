"""Issues per sigil: /api/sigils/{name}/issues/* and the cross-sigil list /api/issues.

Same visibility as the sigil itself (an invisible sigil answers 404, issues never reveal it). With accounts off
the whole feature answers 404 (``issues: false`` in GET /api/auth/me). Labels: ``LabelHandlers``, re-exported below.
"""

from typing import Any

from sigil_ui.auth import policy
from sigil_ui.auth.issue_store import IssueQuery, colour_map
from sigil_ui.auth.mentions import parse_mentions
from sigil_ui.auth.models import Principal, SigilMeta
from sigil_ui.errors import forbidden, invalid, not_found
from sigil_ui.web.handlers.issue_validation import (
    EXCERPT, MAX_ASSIGNABLE, MAX_BODY, MAX_COMMENT, MAX_TITLE, RESOLUTIONS, STATES, SigilScoped, _assignees, _labels,
    _mentioned, _text, _update_targets)
from sigil_ui.web.handlers.label_handlers import LabelHandlers  # noqa: F401 (re-export: server.py, tests)
from sigil_ui.web.http import Request, Response, json_response
from sigil_ui.web.params import DEFAULT_PER_PAGE, json_object, page_params


class IssueHandlers(SigilScoped):
    # -- guards ----------------------------------------------------------------
    def _issue(self, name: str, request: Request) -> dict:
        try:
            number = int(request.params['n'])
        except ValueError:
            raise not_found('issue') from None
        found = self.store.issue(name, number)
        if found is None:
            raise not_found('issue')
        return found

    @staticmethod
    def _can_touch_comment(who: Principal, meta: SigilMeta, issue: dict, comment: dict) -> bool:
        return who.is_signed_in and (who.name in (comment['author'], issue['author']) or policy.can_manage(who, meta))

    @staticmethod
    def _permissions(who: Principal, meta: SigilMeta, issue: dict) -> dict:
        mine = who.is_signed_in and who.name == issue['author']
        return {
            'comment': who.is_signed_in,
            'edit': mine or (who.is_signed_in and policy.can_manage(who, meta)),  # title and body
            'state': mine or policy.can_edit(who, meta),  # close/reopen, labels and assignees
            'delete': mine or (who.is_signed_in and policy.can_manage(who, meta)),  # same rule as delete()
        }

    def _present(self, who: Principal, meta: SigilMeta, issue: dict) -> dict:
        comments = []
        for c in issue['comments']:
            touch = c['kind'] == 'comment' and self._can_touch_comment(who, meta, issue, c)
            comments.append({**c, 'can_edit': touch, 'can_delete': touch})
        colours = self.store.label_colors([issue['sigil']])
        return {**issue, 'comments': comments, 'label_colors': colour_map(colours, issue['sigil'], issue['labels']),
                'permissions': self._permissions(who, meta, issue)}

    # -- notifications ---------------------------------------------------------------
    def _notify(self, name: str, meta: SigilMeta, number: int, actor: str, people: dict[str, Principal],
                targets: list[tuple[str, str, str]]) -> None:
        """Queue (user, kind, excerpt) notifications. Earlier targets win per user; the actor is only notified of 'assigned'."""
        rows, seen = [], set()
        for user, kind, excerpt in targets:
            person = people.get(user)
            if user in seen or (user == actor and kind != 'assigned') or person is None or not policy.can_view(person, meta):
                continue
            seen.add(user)
            rows.append((user, kind, name, number, actor, excerpt))
        self.store.add_notifications(rows)

    # -- lists -----------------------------------------------------------------
    def _query(self, request: Request, sigils: list[str] | None, author: str | None) -> IssueQuery:
        q = request.query
        state = q.get('state', '')
        if state and state not in STATES:
            raise invalid('state must be open or closed')
        assignee = q.get('assignee', '').strip()
        if assignee == 'me':
            self.access.require_signed_in(request.principal)
            assignee = request.principal.name
        page, per_page = page_params(q, DEFAULT_PER_PAGE)
        return IssueQuery(sigils=sigils, author=author, state=state or None, text=q.get('q', '').strip(),
                          label=q.get('label', '').strip(), assignee=assignee or None, page=page, per_page=per_page)

    def _page(self, query: IssueQuery) -> Response:
        result = self.store.issue_page(query)
        colours = self.store.label_colors(sorted({i['sigil'] for i in result['items']}))
        items = [{**i, 'label_colors': colour_map(colours, i['sigil'], i['labels'])} for i in result['items']]
        return json_response({'items': items, 'total': result['total'], 'pages': result['pages'],
                              'page': result['page'], 'per_page': query.per_page, 'counts': result['counts']})

    def list(self, request: Request) -> Response:
        name, _meta = self._sigil(request)
        return self._page(self._query(request, [name], None))

    def list_all(self, request: Request) -> Response:
        who = request.principal
        scope = request.query.get('scope', 'all-visible')
        if scope not in ('mine', 'all-visible'):
            raise invalid('scope must be mine or all-visible')
        author = None
        if scope == 'mine':
            self.access.require_signed_in(who)
            author = who.name
        sigils = self.access.listed(who, self.store.issue_sigils())
        return self._page(self._query(request, sigils, author))

    def count(self, request: Request) -> Response:
        name, _meta = self._sigil(request)
        return json_response(self.store.state_counts(name))

    def assignable(self, request: Request) -> Response:
        """Usernames to autocomplete as assignees: edit rights, or a participant who can still view the sigil."""
        name, meta = self._sigil(request)
        self.access.require_signed_in(request.principal)
        prefix = request.query.get('q', '').strip().lower()
        people = self.access.people()
        participants = self.store.issue_participants(name)
        names = [n for n, person in people.items() if n.lower().startswith(prefix)
                 and (policy.can_edit(person, meta) or (n in participants and policy.can_view(person, meta)))]
        return json_response(sorted(names, key=str.lower)[:MAX_ASSIGNABLE])

    # -- issues ----------------------------------------------------------------
    def create(self, request: Request) -> Response:
        name, meta = self._sigil(request)
        who = request.principal
        self.access.require_signed_in(who)
        body = json_object(request)
        people = self.access.people()
        title = _text(body.get('title'), 'title', MAX_TITLE, required=True)
        text = _text(body.get('body', ''), 'body', MAX_BODY, required=False)
        assignees = _assignees(body.get('assignees', []), meta, people)
        number = self.store.add_issue(name, who.name, title, text, _labels(body.get('labels', [])), assignees)
        self._notify(name, meta, number, who.name, people, [
            *((u, 'mention', text[:EXCERPT]) for u in _mentioned(text, meta, people)),
            *((u, 'assigned', text[:EXCERPT]) for u in assignees)])
        return json_response(self._present(who, meta, self.store.issue(name, number)), 201)

    def get(self, request: Request) -> Response:
        name, meta = self._sigil(request)
        return json_response(self._present(request.principal, meta, self._issue(name, request)))

    def update(self, request: Request) -> Response:
        name, meta = self._sigil(request)
        who = request.principal
        issue = self._issue(name, request)
        self.access.require_signed_in(who)
        body = json_object(request)
        people = self.access.people()
        permissions = self._permissions(who, meta, issue)
        changes: dict[str, Any] = {}
        for field, limit, required in (('title', MAX_TITLE, True), ('body', MAX_BODY, False)):
            if field in body:
                changes[field] = _text(body[field], field, limit, required=required)
        if changes and not permissions['edit']:
            raise forbidden('only the issue author or a sigil admin can edit the title and text')
        if 'labels' in body:
            changes['labels'] = _labels(body['labels'])
        if 'assignees' in body:
            changes['assignees'] = _assignees(body['assignees'], meta, people)
        if 'resolution' in body and (body.get('state') != 'closed' or body['resolution'] not in RESOLUTIONS):
            raise invalid('resolution must be "resolved", and only goes with state "closed"')
        if 'state' in body:
            if body['state'] not in STATES:
                raise invalid('state must be open or closed')
            changes['state'] = body['state']
            changes['resolution'] = body.get('resolution', '') if body['state'] == 'closed' else ''
        if not changes:
            raise invalid('nothing to change: send title, body, labels, assignees or state')
        if {'labels', 'state', 'assignees'} & changes.keys() and not permissions['state']:
            raise forbidden('only the issue author or someone who can edit the sigil can change state, labels and assignees')
        self.store.update_issue(name, issue['number'], changes, who.name)
        updated = self.store.issue(name, issue['number'])
        self._notify(name, meta, issue['number'], who.name, people, _update_targets(issue, updated, changes, meta, people))
        return json_response(self._present(who, meta, updated))

    def delete(self, request: Request) -> Response:
        name, meta = self._sigil(request)
        who = request.principal
        issue = self._issue(name, request)
        self.access.require_signed_in(who)
        if who.name != issue['author'] and not policy.can_manage(who, meta):
            raise forbidden('only the issue author or a sigil admin can delete an issue')
        self.store.delete_issue(name, issue['number'])
        return json_response({'ok': True})

    # -- comments --------------------------------------------------------------
    def add_comment(self, request: Request) -> Response:
        name, meta = self._sigil(request)
        who = request.principal
        issue = self._issue(name, request)
        self.access.require_signed_in(who)
        text = _text(json_object(request).get('body'), 'body', MAX_COMMENT, required=True)
        people = self.access.people()
        self.store.add_comment(name, issue['number'], who.name, text)
        participants = [issue['author'], *issue['assignees'], *(c['author'] for c in issue['comments'] if c['kind'] == 'comment')]
        self._notify(name, meta, issue['number'], who.name, people, [
            *((u, 'mention', text[:EXCERPT]) for u in _mentioned(text, meta, people)),
            *((u, 'comment', text[:EXCERPT]) for u in participants)])
        return json_response(self._present(who, meta, self.store.issue(name, issue['number'])), 201)

    def _own_comment(self, request: Request) -> tuple[str, SigilMeta, dict, dict]:
        name, meta = self._sigil(request)
        issue = self._issue(name, request)
        try:
            comment = self.store.comment(name, issue['number'], int(request.params['cid']))
        except ValueError:
            comment = None
        if comment is None or comment['kind'] != 'comment':  # timeline events are not comments
            raise not_found('comment')
        self.access.require_signed_in(request.principal)
        if not self._can_touch_comment(request.principal, meta, issue, comment):
            raise forbidden('only the comment author, the issue author or a sigil admin can do that')
        return name, meta, issue, comment

    def edit_comment(self, request: Request) -> Response:
        name, meta, issue, comment = self._own_comment(request)
        text = _text(json_object(request).get('body'), 'body', MAX_COMMENT, required=True)
        people = self.access.people()
        self.store.update_comment(comment['id'], text)
        seen = set(parse_mentions(comment['body']))
        self._notify(name, meta, issue['number'], request.principal.name, people, [
            (u, 'mention', text[:EXCERPT]) for u in _mentioned(text, meta, people) if u not in seen])
        return json_response(self._present(request.principal, meta, self.store.issue(name, issue['number'])))

    def delete_comment(self, request: Request) -> Response:
        name, meta, issue, comment = self._own_comment(request)
        self.store.delete_comment(comment['id'])
        return json_response(self._present(request.principal, meta, self.store.issue(name, issue['number'])))

    def routes(self) -> list:
        base = '/api/sigils/{name}/issues'
        return [
            ('GET', '/api/issues', self.list_all),
            ('GET', base, self.list),
            ('POST', base, self.create),
            ('GET', base + '/count', self.count),
            ('GET', '/api/sigils/{name}/assignable', self.assignable),
            ('GET', base + '/{n}', self.get),
            ('PATCH', base + '/{n}', self.update),
            ('DELETE', base + '/{n}', self.delete),
            ('POST', base + '/{n}/comments', self.add_comment),
            ('PATCH', base + '/{n}/comments/{cid}', self.edit_comment),
            ('DELETE', base + '/{n}/comments/{cid}', self.delete_comment),
        ]
