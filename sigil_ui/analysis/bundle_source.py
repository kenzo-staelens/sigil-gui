from pathlib import Path
from typing import Any

from sigil.datasource import DataSource

from sigil_ui.model.paths import glob_matches
from sigil_ui.model.projection import Files
from sigil_ui.model.yamlio import load_yaml


class BundleSource(DataSource):
    """Sigil datasource that reads from in-memory files instead of a directory.

    Lets us run sigil's own parser/resolver/builder on unsaved edits.
    """

    def __init__(self, files: Files):
        self.files = files

    def read(self, root_path: Path | str, filename: str) -> Any:
        if filename not in self.files:
            raise FileNotFoundError(filename)
        return load_yaml(self.files[filename], filename)

    def read_configuration(self, root_path: Path | str, target: Any) -> dict | None:
        try:
            return self.read(root_path, target)
        except Exception:
            return None

    def read_includes(self, root_path: Path | str, manifest: dict) -> list:
        return [
            path
            for pattern in manifest.get('include') or []
            for path in sorted(self.files)
            if glob_matches(str(pattern), path)
        ]
