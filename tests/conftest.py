"""Shared pytest setup. Loaded once by the xdist controller, before any worker starts, so deps are vendored once."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.dont_write_bytecode = True  # same as python3 -B: no __pycache__ from the test modules or sigil_ui

from sigil_ui.bootstrap import ensure_dependencies  # noqa: E402

ensure_dependencies()
