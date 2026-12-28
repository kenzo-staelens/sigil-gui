"""Make ``py main.py`` work without a manual install.

Missing dependencies are vendored into ``<project>/.deps`` (never into the
user's site-packages). The install happens in a scratch directory that is
renamed into place at the end, so an interrupted run leaves nothing behind.
"""

import importlib
import logging
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
DEPS_DIR = ROOT / '.deps'
REQUIREMENTS = ['sigil-cli>=1.7.1', 'pyyaml>=6']
IMPORT_NAMES = ['sigil', 'yaml']


def _importable() -> bool:
    importlib.invalidate_caches()
    try:
        for name in IMPORT_NAMES:
            importlib.import_module(name)
    except ImportError:
        return False
    return True


def _vendor_requirements() -> None:
    scratch = Path(tempfile.mkdtemp(prefix='.deps-', dir=ROOT))
    try:
        _logger.info('installing %s into %s (first run only)', REQUIREMENTS, DEPS_DIR)
        subprocess.run(
            [
                sys.executable,
                '-m',
                'pip',
                'install',
                '--quiet',
                '--disable-pip-version-check',
                '--target',
                str(scratch),
                *REQUIREMENTS,
            ],
            check=True,
        )
        shutil.rmtree(DEPS_DIR, ignore_errors=True)
        scratch.rename(DEPS_DIR)
    except (subprocess.CalledProcessError, FileNotFoundError, OSError) as e:
        shutil.rmtree(scratch, ignore_errors=True)
        raise SystemExit(
            f'could not install {REQUIREMENTS} (is pip available and online?): {e}'
        ) from e


def ensure_dependencies() -> None:
    if DEPS_DIR.is_dir():
        sys.path.insert(0, str(DEPS_DIR))
    if _importable():
        return
    _vendor_requirements()
    sys.path.insert(0, str(DEPS_DIR))
    if not _importable():
        raise SystemExit(f'{REQUIREMENTS} still not importable after install')
