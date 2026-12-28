"""The "code view": manifest and command definitions as one editable yaml document."""

from typing import Any

from sigil_ui.errors import invalid

from .paths import check_key
from .yamlio import dump_yaml, load_yaml


def view_to_code(view: dict[str, Any]) -> str:
    commands = {key: command['def'] for key, command in (view.get('commands') or {}).items()}
    return dump_yaml({'manifest': view.get('manifest') or {}, 'commands': commands})


def code_to_view(text: str) -> dict[str, Any]:
    """Inverse of ``view_to_code``; the file each command lives in is the caller's to keep."""
    data = load_yaml(text, 'code') or {}
    if not isinstance(data, dict) or not isinstance(data.get('manifest') or {}, dict):
        raise invalid('code must be a mapping with "manifest" and "commands"')
    commands = data.get('commands') or {}
    if not isinstance(commands, dict):
        raise invalid('"commands" must be a mapping of key to command definition')
    for key, definition in commands.items():
        check_key(str(key))
        if not isinstance(definition, dict):
            raise invalid(f'command {key!r} must be a mapping')
    return {'manifest': data.get('manifest') or {}, 'commands': {str(k): v for k, v in commands.items()}}
