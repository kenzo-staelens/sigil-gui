"""@mentions in issue text. Pure: checking that a name is a real account that can view the sigil is the caller's job."""

import re

_FENCE = re.compile(r'(```|~~~).*?\1', re.DOTALL)
_INLINE_CODE = re.compile(r'`[^`\n]*`')
# an @ glued to a word (a@b.com) is not a mention; names may contain . @ - _ like accounts do
_MENTION = re.compile(r'(?<![A-Za-z0-9_.@-])@([A-Za-z0-9][A-Za-z0-9_.@-]{0,63})')


def parse_mentions(text: str) -> list[str]:
    """Distinct names mentioned in ``text`` (code blocks and inline code skipped), in order of first mention."""
    visible = _INLINE_CODE.sub(' ', _FENCE.sub(' ', text))
    names = [name.rstrip('.-@') for name in _MENTION.findall(visible)]  # "@ann." at the end of a sentence
    return list(dict.fromkeys(name for name in names if name))
