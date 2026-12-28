"""Filesystem repository: ``<data_dir>/<sigil name>/`` in sigil's native layout."""

import logging
import shutil
import tempfile
from pathlib import Path

from sigil_ui.errors import conflict, not_found
from sigil_ui.model.paths import check_name, check_relpath
from sigil_ui.model.projection import Files

_logger = logging.getLogger(__name__)


class FsStore:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        data_dir.mkdir(parents=True, exist_ok=True)

    def _dir(self, name: str) -> Path:
        return self.data_dir / check_name(name)

    def names(self) -> list[str]:
        return sorted(
            p.name
            for p in self.data_dir.iterdir()
            if p.is_dir() and not p.name.startswith('.')
        )

    def stamp(self, name: str) -> tuple[int, int]:
        """Changes whenever the sigil is written: every write swaps in a new directory."""
        stat = self._dir(name).stat()
        return stat.st_ino, stat.st_mtime_ns

    def exists(self, name: str) -> bool:
        return self._dir(name).is_dir()

    def read(self, name: str) -> Files:
        root = self._dir(name)
        if not root.is_dir():
            raise not_found(f'sigil {name!r}')
        files: Files = {}
        for path in sorted(root.rglob('*')):
            if not path.is_file() or '__pycache__' in path.parts:
                continue
            try:
                files[path.relative_to(root).as_posix()] = path.read_text()
            except UnicodeDecodeError:
                _logger.debug('skipping non-text file %s', path)
        return files

    def write(self, name: str, files: Files) -> None:
        """Replace a sigil atomically: build next to it, then swap."""
        target = self._dir(name)
        staging = Path(tempfile.mkdtemp(prefix='.staging-', dir=self.data_dir))
        try:
            for rel, text in files.items():
                path = staging / check_relpath(rel)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text)
            self._carry_over_binaries(target, staging, files)
            self._swap(staging, target)
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise

    def _carry_over_binaries(self, target: Path, staging: Path, files: Files) -> None:
        """Binary files are invisible to the editor (``read`` skips them) so a save must not drop them."""
        if not target.is_dir():
            return
        for path in target.rglob('*'):
            rel = path.relative_to(target)
            if not path.is_file() or '__pycache__' in rel.parts or rel.as_posix() in files:
                continue
            if (staging / rel).exists():
                continue
            try:
                path.read_text()
            except UnicodeDecodeError:
                (staging / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, staging / rel)

    def _swap(self, staging: Path, target: Path) -> None:
        backup = target.with_name(f'.old-{target.name}')
        shutil.rmtree(backup, ignore_errors=True)
        if target.exists():
            target.rename(backup)
        try:
            staging.rename(target)
        except BaseException:
            if backup.exists():
                backup.rename(target)
            raise
        shutil.rmtree(backup, ignore_errors=True)

    def delete(self, name: str) -> None:
        root = self._dir(name)
        if not root.is_dir():
            raise not_found(f'sigil {name!r}')
        shutil.rmtree(root)
        _logger.info('deleted sigil %s', name)

    def rename(self, old: str, new: str) -> None:
        source, target = self._dir(old), self._dir(new)
        if target.exists():
            raise conflict(f'a sigil named {new!r} already exists')
        source.rename(target)
        _logger.info('renamed sigil %s -> %s', old, new)
