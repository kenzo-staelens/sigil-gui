"""Zip import/export of a sigil, hardened against hostile archives."""

import io
import zipfile
from pathlib import PurePosixPath

from sigil_ui.errors import invalid
from sigil_ui.model.paths import MANIFEST_NAMES, check_relpath
from sigil_ui.model.projection import Files

MAX_ENTRIES = 2000
MAX_TOTAL_BYTES = 20 * 1024 * 1024
SKIPPED_PARTS = {'__pycache__', '.git', '.venv', '.deps'}


def export_zip_into(archive: zipfile.ZipFile, files: Files, prefix: str = '') -> None:
    """Writes ``files`` into ``archive`` under ``prefix`` (include the trailing '/' in it, if wanted)."""
    for path, text in files.items():
        archive.writestr(f'{prefix}{path}', text)


def export_zip(files: Files) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        export_zip_into(archive, files)
    return buffer.getvalue()


def _strip_common_dir(names: list[str]) -> str:
    """Zips of a folder usually nest everything in one top-level directory."""
    if any(m in names for m in MANIFEST_NAMES):
        return ''
    tops = {PurePosixPath(n).parts[0] for n in names}
    if len(tops) == 1:
        top = tops.pop()
        if any(f'{top}/{m}' in names for m in MANIFEST_NAMES):
            return f'{top}/'
    raise invalid(f'archive has no {MANIFEST_NAMES[0]} or {MANIFEST_NAMES[1]}')


def _read_members(archive: zipfile.ZipFile) -> dict[str, zipfile.ZipInfo]:
    infos = [i for i in archive.infolist() if not i.is_dir()]
    if len(infos) > MAX_ENTRIES:
        raise invalid(f'archive has more than {MAX_ENTRIES} files')
    if sum(i.file_size for i in infos) > MAX_TOTAL_BYTES:
        raise invalid('archive is too large when unpacked')
    return {i.filename: i for i in infos}


def import_zip(data: bytes) -> Files:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise invalid('not a zip archive') from e
    with archive:
        members = _read_members(archive)
        prefix = _strip_common_dir(list(members))
        files: Files = {}
        for name, info in members.items():
            rel = name.removeprefix(prefix)
            if not name.startswith(prefix) or SKIPPED_PARTS & set(rel.split('/')):
                continue
            try:
                files[check_relpath(rel)] = archive.read(info).decode()
            except UnicodeDecodeError:
                continue  # binary files have no place in a sigil
    return files
