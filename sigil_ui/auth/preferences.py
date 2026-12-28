"""Per-account preferences: the allowed keys, their defaults and server side validation."""

from collections.abc import Callable

from sigil_ui.errors import AppError

from .models import VISIBILITIES

THEMES = ('dark', 'light', 'paper', 'midnight', 'cobalt', 'crimson')  # = [data-theme] in static/css/themes.css
DEFAULTS = {'theme': '', 'default_visibility': 'private', 'default_collection_id': '', 'show_arguments': False}


def bad_request(message: str) -> AppError:
    return AppError(400, message)


def _theme(value) -> str:
    if value != '' and value not in THEMES:
        raise bad_request(f'theme must be empty (follow the system) or one of {", ".join(THEMES)}')
    return value


def _visibility(value) -> str:
    if value not in VISIBILITIES:
        raise bad_request(f'default_visibility must be one of {", ".join(VISIBILITIES)}')
    return value


def _collection_id(value) -> int | str:
    if value in ('', None):
        return ''
    if isinstance(value, bool) or not isinstance(value, int):
        raise bad_request('default_collection_id must be a collection id or empty')
    return value


def _flag(value) -> bool:
    if not isinstance(value, bool):
        raise bad_request('show_arguments must be true or false')
    return value


VALIDATORS = {'theme': _theme, 'default_visibility': _visibility, 'default_collection_id': _collection_id,
              'show_arguments': _flag}


def merged(stored: dict, update: object, usable: Callable[[int], bool] | None = None) -> dict:
    """The full preferences after applying a partial ``update``; keys never saved get their default.

    ``usable(collection_id)`` decides whether a chosen default collection may be used by this account.
    """
    if not isinstance(update, dict):
        raise bad_request('send a json object of preferences')
    if unknown := sorted(set(update) - set(DEFAULTS)):
        raise bad_request(f'unknown preference: {", ".join(unknown)}')
    result = {key: stored.get(key, default) for key, default in DEFAULTS.items()}
    result.update({key: VALIDATORS[key](value) for key, value in update.items()})
    chosen = result['default_collection_id']
    if 'default_collection_id' in update and chosen != '' and usable is not None and not usable(chosen):
        raise bad_request('default_collection_id is not a collection you can use')
    return result
