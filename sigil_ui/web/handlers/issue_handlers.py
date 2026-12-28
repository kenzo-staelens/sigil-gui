"""Issues per sigil: /api/sigils/{name}/issues/* and the cross-sigil list /api/issues.

Same visibility as the sigil itself (an invisible sigil answers 404, issues never reveal it). With accounts off
the whole feature answers 404 (``issues: false`` in GET /api/auth/me). Labels: ``LabelHandlers`` below.
"""

import re
from typing import Any
from urllib.parse import unquote

from sigil_ui.auth import policy
from sigil_ui.auth.access import AccessControl
from sigil_ui.auth.issue_store import IssueQuery, colour_map, default_label_color
from sigil_ui.auth.mentions import parse_mentions
from sigil_ui.auth.models import Principal, SigilMeta
from sigil_ui.auth.store import AuthStore
from sigil_ui.errors import conflict, forbidden, invalid, not_found
from sigil_ui.repository import Repository
from sigil_ui.web.handlers.sigil_handlers import DEFAULT_PER_PAGE, MAX_PER_PAGE, _int
from sigil_ui.web.http import Request, Response, json_response

MAX_TITLE, MAX_BODY, MAX_COMMENT = 200, 20000, 10000
MAX_LABELS, MAX_LABEL = 5, 30
MAX_ASSIGNEES, MAX_ASSIGNABLE, MAX_MENTIONS = 5, 10, 10
EXCERPT = 120  # characters of the triggering text kept in a notification
STATES = ('open', 'closed')
COLOUR = re.compile(r'^#[0-9a-fA-F]{6}$')
MAX_DESCRIPTION = 100


def _text(value: Any, field: str, limit: int, *, required: bool) -> str:
    """A raw string (kept as typed) of at most ``limit`` characters; ``required`` means not blank."""
    if not isinstance(value, str):
        raise invalid(f'"{field}" must be text')
    if required and not value.strip():
        raise invalid(f'"{field}" is required')
    if len(value) > limit:
        raise invalid(f'"{field}" is too long (max {limit} characters)')
    return value.strip() if field == 'title' else value


def _labels(value: Any) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise invalid('"labels" must be a list of text')
    cleaned: dict[str, str] = {}
    for label in (v.strip() for v in value):
        if not 1 <= len(label) <= MAX_LABEL:
            raise invalid(f'a label is 1 to {MAX_LABEL} characters')
        cleaned.setdefault(label.lower(), label)
    if len(cleaned) > MAX_LABELS:
        raise invalid(f'at most {MAX_LABELS} labels')
    return list(cleaned.values())


def _label_text(value: Any) -> str:
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= MAX_LABEL:
        raise invalid(f'a label is 1 to {MAX_LABEL} characters')
    return value.strip()


def _colour(value: Any) -> str | None:
    if value is None:
        return None  # back to the default colour
    if not isinstance(value, str) or not COLOUR.match(value):
        raise invalid('"color" must be #rrggbb')
    return value.lower()


def _description(value: Any) -> str:
    if not isinstance(value, str) or len(value) > MAX_DESCRIPTION:
        raise invalid(f'"description" must be text of at most {MAX_DESCRIPTION} characters')
    return value.strip()


def _assignees(value: Any, meta: SigilMeta, people: dict[str, Principal]) -> list[str]:
    """Distinct usernames, each an account that can view the sigil."""
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise invalid('"assignees" must be a list of usernames')
    names = list(dict.fromkeys(v.strip() for v in value))
    if len(names) > MAX_ASSIGNEES:
        raise invalid(f'at most {MAX_ASSIGNEES} assignees')
    for name in names:
        person = people.get(name)
        if person is None or not policy.can_view(person, meta):
            raise invalid(f'{name!r} cannot be assigned: only accounts that can view this sigil')
    return names


def _mentioned(text: str, meta: SigilMeta, people: dict[str, Principal]) -> list[str]:
    """Mentioned accounts that can view the sigil, at most ``MAX_MENTIONS``."""
    return [n for n in parse_mentions(text) if n in people and policy.can_view(people[n], meta)][:MAX_MENTIONS]


def _object(request: Request) -> dict:
    body = request.json()
    if not isinstance(body, dict):
        raise invalid('send a json object')
    return body


def _update_targets(before: dict, after: dict, changes: dict, meta: SigilMeta,
                    people: dict[str, Principal]) -> list[tuple[str, str, str]]:
    """Notification targets of an issue edit: new mentions, newly assigned, and state changes."""
    targets: list[tuple[str, str, str]] = []
    if 'body' in changes:  # only mentions that are new in this edit
        seen = set(parse_mentions(before['body']))
        targets += [(u, 'mention', after['body'][:EXCERPT]) for u in _mentioned(after['body'], meta, people) if u not in seen]
    targets += [(u, 'assigned', after['body'][:EXCERPT]) for u in after['assignees'] if u not in before['assignees']]
    if 'state' in changes and changes['state'] != before['state']:
        targets += [(u, 'state', '') for u in [after['author'], *after['assignees']]]
    return targets


def issue_store(access: AccessControl) -> AuthStore:
    if access.store is None:
        raise not_found('issues')  # accounts off: feature disabled
    return access.store


class IssueHandlers:
    def __init__(self, access: AccessControl, repository: Repository):
        self.access = access
        self.repository = repository

    # -- guards ----------------------------------------------------------------
    @property
    def store(self) -> AuthStore:
        return issue_store(self.access)

    def _sigil(self, request: Request) -> tuple[str, SigilMeta]:
        """Name and sharing of the sigil in the path; 404 unless the caller can view it."""
        name = request.params['name']
        _ = self.store
        meta = self.access.viewable(request.principal, name)
        if not self.repository.store.exists(name):
            raise not_found(f'sigil {name!r}')
        return name, meta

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

    def _present(self, who: Principal, meta: SigilMeta, issue: dict) -> dict:
        mine = who.is_signed_in and who.name == issue['author']
        comments = [{**c, 'can_edit': self._can_touch_comment(who, meta, issue, c),
                     'can_delete': self._can_touch_comment(who, meta, issue, c)} for c in issue['comments']]
        colours = self.store.label_colors([issue['sigil']])
        return {**issue, 'comments': comments, 'label_colors': colour_map(colours, issue['sigil'], issue['labels']),
                'permissions': {
                    'comment': who.is_signed_in,
                    'edit': mine or (who.is_signed_in and policy.can_manage(who, meta)),  # title and body
                    'state': mine or policy.can_edit(who, meta),  # close/reopen, labels and assignees
                }}

    # -- notifications ---------------------------------------------------------------
    def _notify(self, name: str, meta: SigilMeta, number: int, actor: str, people: dict[str, Principal],
                targets: list[tuple[str, str, str]]) -> None:
        """Queue (user, kind, excerpt) notifications. Earlier targets win per user; never to the actor."""
        rows, seen = [], {actor}
        for user, kind, excerpt in targets:
            person = people.get(user)
            if user in seen or person is None or not policy.can_view(person, meta):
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
        return IssueQuery(sigils=sigils, author=author, state=state or None, text=q.get('q', '').strip(),
                          label=q.get('label', '').strip(), assignee=assignee or None,
                          page=max(_int(q.get('page'), 1), 1),
                          per_page=min(max(_int(q.get('per_page'), DEFAULT_PER_PAGE), 1), MAX_PER_PAGE))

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
        body = _object(request)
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
        body = _object(request)
        people = self.access.people()
        present = self._present(who, meta, issue)['permissions']
        changes: dict[str, Any] = {}
        for field, limit, required in (('title', MAX_TITLE, True), ('body', MAX_BODY, False)):
            if field in body:
                changes[field] = _text(body[field], field, limit, required=required)
        if changes and not present['edit']:
            raise forbidden('only the issue author or a sigil admin can edit the title and text')
        if 'labels' in body:
            changes['labels'] = _labels(body['labels'])
        if 'assignees' in body:
            changes['assignees'] = _assignees(body['assignees'], meta, people)
        if 'state' in body:
            if body['state'] not in STATES:
                raise invalid('state must be open or closed')
            changes['state'] = body['state']
        if not changes:
            raise invalid('nothing to change: send title, body, labels, assignees or state')
        if {'labels', 'state', 'assignees'} & changes.keys() and not present['state']:
            raise forbidden('only the issue author or someone who can edit the sigil can change state, labels and assignees')
        self.store.update_issue(name, issue['number'], changes)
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
        text = _text(_object(request).get('body'), 'body', MAX_COMMENT, required=True)
        people = self.access.people()
        self.store.add_comment(name, issue['number'], who.name, text)
        participants = [issue['author'], *issue['assignees'], *(c['author'] for c in issue['comments'])]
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
        if comment is None:
            raise not_found('comment')
        self.access.require_signed_in(request.principal)
        if not self._can_touch_comment(request.principal, meta, issue, comment):
            raise forbidden('only the comment author, the issue author or a sigil admin can do that')
        return name, meta, issue, comment

    def edit_comment(self, request: Request) -> Response:
        name, meta, issue, comment = self._own_comment(request)
        text = _text(_object(request).get('body'), 'body', MAX_COMMENT, required=True)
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


class LabelHandlers(IssueHandlers):
    """The label catalogue of a sigil: /api/sigils/{name}/labels. Changing it needs the right to edit the sigil."""

    def _param(self, request: Request) -> str:
        return _label_text(unquote(request.params['label']))

    def _table(self, name: str) -> list[dict]:
        """Every label of the sigil (catalogue entries and labels used on issues), sorted by name."""
        catalog = self.store.label_catalog(name)
        usage = self.store.label_usage(name)
        rows = []
        for key in sorted(set(catalog) | set(usage)):
            stored, used = catalog.get(key), usage.get(key)
            label = stored['name'] if stored else used['name']
            colour = stored['color'] if stored and stored['color'] else default_label_color(label)
            rows.append({'name': label, 'color': colour,
                         'description': stored['description'] if stored else '',
                         'count_open': used['open'] if used else 0})
        return rows

    def _entry(self, name: str, label: str) -> dict | None:
        return next((row for row in self._table(name) if row['name'].lower() == label.lower()), None)

    def _writable(self, request: Request) -> tuple[str, SigilMeta]:
        name, _meta = self._sigil(request)
        self.access.require_signed_in(request.principal)
        return name, self.access.editable(request.principal, name)

    def list_labels(self, request: Request) -> Response:
        name, _meta = self._sigil(request)
        return json_response(self._table(name))

    def put_label(self, request: Request) -> Response:
        name, _meta = self._writable(request)
        label = self._param(request)
        body = _object(request)
        stored = self.store.label_catalog(name).get(label.lower())
        color = stored['color'] if stored else None
        description = stored['description'] if stored else ''
        if 'color' in body:
            color = _colour(body['color'])
        if 'description' in body:
            description = _description(body['description'])
        self.store.put_label(name, label, color, description)
        return json_response(self._entry(name, label))

    def rename_label(self, request: Request) -> Response:
        name, _meta = self._writable(request)
        current = self._entry(name, self._param(request))
        if current is None:
            raise not_found('label')
        new = _label_text(_object(request).get('name'))
        clash = self._entry(name, new)
        if clash and clash['name'].lower() != current['name'].lower():
            raise conflict(f'label {clash["name"]!r} already exists')
        self.store.rename_label(name, current['name'], new)
        return json_response(self._entry(name, new))

    def delete_label(self, request: Request) -> Response:
        name, _meta = self._writable(request)
        current = self._entry(name, self._param(request))
        if current is None:
            raise not_found('label')
        self.store.delete_label(name, current['name'])
        return json_response({'ok': True})

    def routes(self) -> list:
        base = '/api/sigils/{name}/labels'
        return [
            ('GET', base, self.list_labels),
            ('PUT', base + '/{label}', self.put_label),
            ('PATCH', base + '/{label}', self.rename_label),
            ('DELETE', base + '/{label}', self.delete_label),
        ]
