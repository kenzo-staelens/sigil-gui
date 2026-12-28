from typing import Any

from .manifest import dependency_names
from .projection import Files, files_to_view


def root_name(view: dict[str, Any]) -> str | None:
    """Sigils are known to each other by their root command's name."""
    root = view['commands'].get('root')
    return root['def'].get('name') if root else None


def summarize(name: str, files: Files) -> dict[str, Any]:
    try:
        view = files_to_view(files)
    except Exception as e:  # a broken sigil must not take the listing down
        return {'name': name, 'broken': str(e), 'depends': []}
    manifest = view['manifest']
    return {
        'name': name,
        'broken': None,
        'title': manifest.get('name'),
        'description': manifest.get('description') or '',
        'version': manifest.get('version') or '',
        'author': manifest.get('author') or '',
        'depends': dependency_names(manifest),
        'commands': len(view['commands']),
        'scripts': len(view['scripts']),
    }
