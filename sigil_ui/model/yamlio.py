import json
from typing import Any

import yaml

from sigil_ui.errors import invalid


def load_yaml(text: str, path: str = '<text>') -> Any:
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise invalid(f'{path}: not valid yaml ({e})') from e


def dump_yaml(data: Any) -> str:
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)


def dump_data(data: Any, path: str) -> str:
    """Serialise in the format the file already has (``.json`` or yaml)."""
    if path.endswith('.json'):
        return json.dumps(data, indent=2, ensure_ascii=False) + '\n'
    return dump_yaml(data)
