"""Two-way mapping between a sigil's files and the structured view the UI edits.

Files stay the source of truth (so the web datasource can serve them as-is);
the view only exists to make editing pleasant.
"""

from typing import Any

from sigil_ui.errors import invalid

from .paths import MANIFEST, MANIFEST_NAMES, check_key, check_relpath, glob_matches, manifest_path
from .yamlio import dump_data, load_yaml

Files = dict[str, str]
DEFAULT_COMMAND_DIR = 'yml'


def is_asset(path: str, included: set[str]) -> bool:
    """Editable files: anything in a directory that is not a definition file.

    Top level files (manifest, the ``main.py`` entrypoint, README, ...) are left untouched.
    """
    return '/' in path and path not in included


def included_paths(manifest: dict, files: Files) -> list[str]:
    patterns = manifest.get('include') or []
    return [
        path
        for pattern in patterns
        for path in sorted(files)
        if glob_matches(str(pattern), path)
    ]


def _read_manifest(files: Files) -> dict:
    path = manifest_path(files)
    if path is None:
        raise invalid(f'missing {MANIFEST}')
    manifest = load_yaml(files[path], path) or {}
    if not isinstance(manifest, dict):
        raise invalid(f'{path} must be a mapping')
    return manifest


def files_to_view(files: Files) -> dict[str, Any]:
    manifest = _read_manifest(files)
    commands: dict[str, dict[str, Any]] = {}
    for path in included_paths(manifest, files):
        data = load_yaml(files[path], path)
        if not isinstance(data, dict):
            continue
        for key, definition in data.items():
            if isinstance(definition, dict) and key not in commands:
                commands[key] = {'file': path, 'def': definition}
    included = set(included_paths(manifest, files))
    scripts = {p: t for p, t in files.items() if is_asset(p, included)}
    return {'manifest': manifest, 'commands': commands, 'scripts': scripts}


def _group_by_file(commands: dict[str, dict], extension: str) -> dict[str, dict[str, dict]]:
    grouped: dict[str, dict[str, dict]] = {}
    for key, command in commands.items():
        check_key(key)
        path = command.get('file') or f'{DEFAULT_COMMAND_DIR}/{key}.{extension}'
        grouped.setdefault(check_relpath(path), {})[key] = command['def']
    return grouped


def _sync_includes(manifest: dict, files: Files, wanted: set[str]) -> None:
    """Drop literal includes of vanished files, add includes for new ones."""
    include = [str(i) for i in manifest.get('include') or []]
    include = [i for i in include if i in wanted or i not in files]
    for path in sorted(wanted):
        if not any(glob_matches(pattern, path) for pattern in include):
            include.append(path)
    manifest['include'] = include


def view_to_files(view: dict[str, Any], old: Files) -> Files:
    manifest = dict(view.get('manifest') or {})
    manifest_file = manifest_path(old) or MANIFEST
    grouped = _group_by_file(view.get('commands') or {}, manifest_file.rsplit('.', 1)[1])
    old_manifest = _read_manifest(old) if manifest_path(old) else {}
    old_included = set(included_paths(old_manifest, old))

    files: Files = {
        p: t
        for p, t in old.items()
        if p not in MANIFEST_NAMES and p not in old_included and not is_asset(p, old_included)
    }
    for path, group in grouped.items():
        files[path] = dump_data(group, path)
    _sync_includes(manifest, files, set(grouped))
    files[manifest_file] = dump_data(manifest, manifest_file)
    for path, text in (view.get('scripts') or {}).items():
        files[check_relpath(path)] = text
    return files
