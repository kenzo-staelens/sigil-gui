"""Starter files for a new sigil: sigil's own ``sigil init`` templates, so the two never drift."""

from importlib.resources import files

from .model.projection import Files

_TEMPLATES = 'sigil.cli_tools.templates'


def _read(file: str, *fmt: str) -> str:
    return files(_TEMPLATES).joinpath(f'{file}.tpl').read_text(encoding='utf-8').format(*fmt)


def script_stub() -> str:
    return _read('root.py')


def new_sigil_files(name: str) -> Files:
    return {
        'manifest.yml': _read('manifest.yml', name),
        'yml/root.yml': _read('root.yml', name),
        'scripts/root.py': script_stub(),
        'main.py': _read('main.py'),
    }
