"""Scripts that are imported by other scripts instead of being run as a command.

Sigil has no notion of this and its manifest schema forbids extra keys, so the mark is a
comment in the file itself (it travels with zip export and the web datasource).
"""

import re

HELPER_MARKER = '# sigil-ui: helper'
_MARKER_RE = re.compile(r'^#\s*sigil-ui:\s*helper\s*$')
_SCAN_LINES = 5


def is_helper(text: str) -> bool:
    return any(_MARKER_RE.match(line.strip()) for line in text.splitlines()[:_SCAN_LINES])
