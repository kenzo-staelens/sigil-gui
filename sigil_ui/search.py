"""Ranking and paging for the sigil lists. Pure functions: a query matches when every word of it does."""

from typing import Any


def _subsequence(word: str, text: str) -> bool:
    letters = iter(text)
    return all(char in letters for char in word)


SIGIL_EXTRA = ('collection_path', 'description')


def _word_score(word: str, summary: dict[str, Any], key: str = 'name', extra: tuple[str, ...] = SIGIL_EXTRA) -> int:
    name = summary[key].lower()
    if name == word:
        return 100
    if name.startswith(word):
        return 80
    if word in name:
        return 60
    if word in ' '.join(str(summary.get(f) or '') for f in extra).lower():
        return 30
    return 10 if len(word) > 2 and _subsequence(word, name) else 0  # typo-tolerant: "snpshot" finds "snapshot"


def score(query: str, summary: dict[str, Any], key: str = 'name', extra: tuple[str, ...] = SIGIL_EXTRA) -> int | None:
    """None when some word of the query matches nothing; higher is better. ``key`` is the main text field, ``extra`` weaker ones."""
    total = 0
    for word in query.lower().split():
        points = _word_score(word, summary, key, extra)
        if not points:
            return None
        total += points
    return total


def search(summaries: list[dict[str, Any]], query: str, key: str = 'name', extra: tuple[str, ...] = SIGIL_EXTRA) -> list[dict[str, Any]]:
    """Matching items, best first (by ``key`` when the query is empty or ties)."""
    if not query.strip():
        return sorted(summaries, key=lambda s: s[key].lower())
    scored = [(score(query, s, key, extra), s) for s in summaries]
    return [s for points, s in sorted(((p, s) for p, s in scored if p is not None),
                                      key=lambda item: (-item[0], item[1][key].lower()))]


def page_of(items: list, page: int, per_page: int) -> tuple[list, int]:
    """(the items of a 1-based page, number of pages); a page past the end is clamped."""
    pages = max(1, -(-len(items) // per_page))
    page = min(max(page, 1), pages)
    return items[(page - 1) * per_page: page * per_page], pages
