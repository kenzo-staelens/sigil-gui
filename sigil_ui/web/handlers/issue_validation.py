"""Limits and validators for issue, comment and label bodies, and the sigil guard the issue and label handlers share.

Same visibility as the sigil itself (an invisible sigil answers 404, issues never reveal it).
"""

import re
from typing import Any

from sigil_ui.auth import policy
from sigil_ui.auth.access import AccessControl
from sigil_ui.auth.mentions import parse_mentions
from sigil_ui.auth.models import Principal, SigilMeta
from sigil_ui.auth.store import AuthStore
from sigil_ui.errors import invalid, not_found
from sigil_ui.repository import Repository
from sigil_ui.web.guards import require_store
from sigil_ui.web.http import Request

MAX_TITLE, MAX_BODY, MAX_COMMENT = 200, 20000, 10000
MAX_LABELS, MAX_LABEL = 5, 30
MAX_ASSIGNEES, MAX_ASSIGNABLE, MAX_MENTIONS = 5, 10, 10
EXCERPT = 120  # characters of the triggering text kept in a notification
STATES = ('open', 'closed')
RESOLUTIONS = ('resolved',)  # a closed issue may carry one; no resolution = plain closed
COLOUR = re.compile(r'^#[0-9a-fA-F]{6}$')
MAX_DESCRIPTION = 100


class SigilScoped:
    """Handlers acting on the sigil in the path: its issue store, and the guard that it is viewable."""

    def __init__(self, access: AccessControl, repository: Repository):
        self.access = access
        self.repository = repository

    @property
    def store(self) -> AuthStore:
        return require_store(self.access, 'issues')  # accounts off: feature disabled

    def _sigil(self, request: Request) -> tuple[str, SigilMeta]:
        """Name and sharing of the sigil in the path; 404 unless the caller can view it."""
        name = request.params['name']
        require_store(self.access, 'issues')  # accounts off: 404 before anything else (people() needs the store)
        meta = self.access.viewable(request.principal, name)
        if not self.repository.store.exists(name):
            raise not_found(f'sigil {name!r}')
        return name, meta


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
