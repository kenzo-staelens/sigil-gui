"""Parsing of query and body values shared by the handlers: numbers, page sizes, JSON objects and ids."""

from typing import TYPE_CHECKING, Any

from sigil_ui.errors import invalid

if TYPE_CHECKING:  # not imported at runtime: auth/preferences.py uses is_id and sigil_ui.web.http imports auth
    from sigil_ui.web.http import Request

DEFAULT_PER_PAGE, MAX_PER_PAGE = 20, 100


def int_param(text: str | None, default: int) -> int:
    try:
        return int(text) if text is not None else default
    except ValueError:
        raise invalid('page and per_page must be numbers') from None


def page_params(query: Any, default: int) -> tuple[int, int]:
    """(page, per_page) of a list query: page from 1, per_page clamped to 1..MAX_PER_PAGE."""
    page = max(int_param(query.get('page'), 1), 1)
    per_page = min(max(int_param(query.get('per_page'), default), 1), MAX_PER_PAGE)
    return page, per_page


def json_object(request: 'Request') -> dict:
    body = request.json()
    if not isinstance(body, dict):
        raise invalid('send a json object')
    return body


def is_id(value: object) -> bool:
    """An int that is not a bool (JSON true is not an id)."""
    return isinstance(value, int) and not isinstance(value, bool)


def id_field(value: object, field: str, noun: str = 'collection id') -> int | None:
    """An optional id: None stays None, anything else must be an id (``noun`` names it in the message)."""
    if value is None:
        return None
    if not is_id(value):
        raise invalid(f'"{field}" must be a {noun}')
    return value
