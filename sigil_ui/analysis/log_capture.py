import contextlib
import logging
import threading
from collections.abc import Generator

from .diagnostic import Diagnostic

# sigil reports problems through the logging module; we listen in while it runs
_LOCK = threading.Lock()  # ponytail: global lock, because logger handlers are global


class _Collector(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.found: list[Diagnostic] = []

    def emit(self, record: logging.LogRecord) -> None:
        level = 'error' if record.levelno >= logging.ERROR else 'warning'
        self.found.append(Diagnostic(level, record.getMessage()))


@contextlib.contextmanager
def capture_sigil_logs() -> Generator[list[Diagnostic]]:
    collector = _Collector()
    sigil_logger = logging.getLogger('sigil')
    with _LOCK:
        sigil_logger.addHandler(collector)
        try:
            yield collector.found
        finally:
            sigil_logger.removeHandler(collector)
