"""Use cases of the repository, independent of HTTP."""

import logging
from typing import Any

from .analysis.diagnostic import Diagnostic
from .analysis.graph import build_graph, find_cycle
from .analysis.validation import validate_files
from .errors import conflict, invalid
from .model.manifest import dependency_names, rename_dependency, rename_inherit
from .model.paths import check_name
from .model.projection import Files, files_to_view, view_to_files
from .model.revision import revision_of
from .model.summary import root_name, summarize
from .store.archive import export_zip, import_zip
from .store.fs_store import FsStore
from .new_sigil import new_sigil_files

_logger = logging.getLogger(__name__)


class Repository:
    def __init__(self, store: FsStore):
        self.store = store
        self._summaries: dict[str, tuple[tuple[int, int], dict[str, Any]]] = {}  # name -> (stamp, summary)

    # -- reading ---------------------------------------------------------
    def summaries(self) -> list[dict[str, Any]]:
        """Parsing every sigil on every request does not scale to thousands: reuse a summary until its sigil is written."""
        fresh = {}
        for name in self.store.names():
            stamp = self.store.stamp(name)
            cached = self._summaries.get(name)
            fresh[name] = cached if cached and cached[0] == stamp else (stamp, summarize(name, self.store.read(name)))
        self._summaries = fresh
        return [summary for _, summary in fresh.values()]

    def graph(self) -> dict[str, Any]:
        return build_graph(self.summaries())

    def files(self, name: str) -> Files:
        return self.store.read(name)

    def get(self, name: str) -> dict[str, Any]:
        files = self.store.read(name)
        return {'name': name, 'revision': revision_of(files), **files_to_view(files)}

    def export(self, name: str) -> bytes:
        return export_zip(self.store.read(name))

    # -- writing ---------------------------------------------------------
    def create(self, name: str) -> dict[str, Any]:
        check_name(name)
        if self.store.exists(name):
            raise conflict(f'a sigil named {name!r} already exists')
        self.store.write(name, new_sigil_files(name))
        _logger.info('created sigil %s', name)
        return self.get(name)

    def fork(self, name: str, new_name: str) -> dict[str, Any]:
        """A copy under a new name (the root command's name is the sigil's identity, so it changes too)."""
        check_name(new_name)
        files = self.store.read(name)
        view = files_to_view(files)
        view['manifest']['name'] = new_name
        if 'root' in view['commands']:
            view['commands']['root']['def']['name'] = new_name
        forked = view_to_files(view, files)
        self._check_save(name, new_name, forked)
        self.store.write(new_name, forked)
        _logger.info('forked %s as %s', name, new_name)
        return self.get(new_name)

    def delete(self, name: str) -> None:
        self.store.delete(name)

    def save(self, name: str, view: dict[str, Any], revision: str | None) -> dict[str, Any]:
        old = self.store.read(name)
        if revision and revision != revision_of(old):
            raise conflict('this sigil changed since you opened it; reload to continue')
        files = view_to_files(view, old)
        new_name = root_name(files_to_view(files)) or name
        self._check_save(name, new_name, files)
        self.store.write(new_name, files)
        if new_name != name:
            self.store.delete(name)
            self._rewrite_dependants(name, new_name)
        _logger.info('saved sigil %s', new_name)
        return {'view': self.get(new_name), 'diagnostics': self._validate(files)}

    def validate(self, name: str, view: dict[str, Any]) -> list[dict[str, str]]:
        old = self.store.read(name) if self.store.exists(name) else {}
        return self._validate(view_to_files(view, old))

    def archive_name(self, data: bytes) -> str:
        """The sigil name an archive would be imported as (its root command's name)."""
        name = root_name(files_to_view(import_zip(data)))
        if not name:
            raise invalid('archive has no root command to name the sigil after')
        return name

    def import_archive(self, data: bytes, overwrite: bool) -> dict[str, Any]:
        files = import_zip(data)
        name = root_name(files_to_view(files))
        if not name:
            raise invalid('archive has no root command to name the sigil after')
        if self.store.exists(name) and not overwrite:
            raise conflict(f'a sigil named {name!r} already exists')
        self._check_save(name, name, files)
        self.store.write(name, files)
        _logger.info('imported sigil %s', name)
        return self.get(name)

    # -- helpers ---------------------------------------------------------
    def _check_save(self, old_name: str, new_name: str, files: Files) -> None:
        check_name(new_name)
        if new_name != old_name and self.store.exists(new_name):
            raise conflict(f'a sigil named {new_name!r} already exists')
        depends = {s['name']: s['depends'] for s in self.summaries()}
        depends.pop(old_name, None)
        depends[new_name] = dependency_names(files_to_view(files)['manifest'])
        if cycle := find_cycle(depends):
            raise invalid(f'circular dependency: {" → ".join(cycle)}')

    def _rewrite_dependants(self, old: str, new: str) -> None:
        """Keep other sigils' ``depends`` pointing at a renamed sigil."""
        for other in self.summaries():
            if old not in other['depends']:
                continue
            files = self.store.read(other['name'])
            view = files_to_view(files)
            changed = [rename_dependency(view['manifest'], old, new)]
            changed += [rename_inherit(c['def'], old, new) for c in view['commands'].values()]
            if any(changed):
                self.store.write(other['name'], view_to_files(view, files))
                _logger.info('%s now depends on %s (was %s)', other['name'], new, old)

    def _validate(self, files: Files) -> list[dict[str, str]]:
        diagnostics: list[Diagnostic] = validate_files(files, self._lookup)
        return [d.to_dict() for d in diagnostics]

    def _lookup(self, name: str) -> Files | None:
        return self.store.read(name) if self.store.exists(name) else None
