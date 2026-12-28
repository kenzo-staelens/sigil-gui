"""Validation and matching of the relative paths that live inside a sigil."""

import fnmatch
import re
from collections.abc import Iterable
from pathlib import PurePosixPath

from sigil_ui.errors import invalid

NAME_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$')
KEY_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_-]{0,63}$')
MANIFEST = 'manifest.yml'
MANIFEST_NAMES = (MANIFEST, 'manifest.json')


def check_name(name: str) -> str:
    if not NAME_RE.match(name) or name in {'.', '..'}:
        raise invalid(
            f'invalid sigil name {name!r}: use letters, digits, "_", "-" or "."'
        )
    return name


def check_key(key: str) -> str:
    if not KEY_RE.match(key):
        raise invalid(f'invalid command key {key!r}: use letters, digits, "_" or "-"')
    return key


def check_relpath(path: str) -> str:
    posix = PurePosixPath(path)
    bad = (
        not path
        or '\\' in path
        or posix.is_absolute()
        or '..' in posix.parts
        or '.' in posix.parts
    )
    if bad:
        raise invalid(f'invalid file path {path!r}')
    return path


def glob_matches(pattern: str, path: str) -> bool:
    """Like pathlib globbing: ``*`` never crosses a ``/``."""
    pattern_parts = pattern.split('/')
    path_parts = path.split('/')
    if len(pattern_parts) != len(path_parts):
        return False
    return all(fnmatch.fnmatchcase(p, g) for g, p in zip(pattern_parts, path_parts))


def manifest_path(paths: Iterable[str]) -> str | None:
    """The manifest file of a sigil (yaml wins if both exist), or None."""
    present = set(paths)
    return next((name for name in MANIFEST_NAMES if name in present), None)
