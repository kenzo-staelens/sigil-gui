"""Collection facets and the collection filter of the sigil search. Pure functions over the collection tree."""

from typing import Any

from sigil_ui.auth.models import Principal

MAX_FACETS = 30
UNCOLLECTED = '__none__'  # value of the ``collection`` query parameter for sigils in no collection


def _parse_id(text: str | None) -> int | None:
    try:
        return int(text) if text is not None else None
    except ValueError:
        return None


def _parent_map(tree: list[dict]) -> dict[int, int | None]:
    return {c['id']: c['parent_id'] for c in tree}


def _chain(parent: dict[int, int | None], collection_id: int | None) -> set[int]:
    """``collection_id`` and its ancestors (empty when it is not in ``parent``)."""
    found: set[int] = set()
    while collection_id in parent:
        found.add(collection_id)
        collection_id = parent[collection_id]
    return found


def _facets(tree: list[dict], direct: dict[int, int], subtree: dict[int, int], needle: str,
            selected: int | None) -> tuple[list[dict[str, Any]], int]:
    """Collection facets in tree order. ``needle`` keeps the matches and their ancestors (``context``).

    The selected collection and its ancestors always stay. Past MAX_FACETS the shallowest go first.
    """
    parent = _parent_map(tree)
    needle = needle.strip().lower()
    matches = {c['id'] for c in tree if needle in c['name'].lower()}
    keep: set[int] = set()
    for match in matches:
        keep |= _chain(parent, match)
    chain = _chain(parent, selected)
    order = {c['id']: i for i, c in enumerate(tree)}
    depth = {c['id']: c['depth'] for c in tree}
    roots_first = sorted(keep | chain, key=lambda cid: (depth[cid], order[cid]))
    picked = set(roots_first[:MAX_FACETS]) | chain
    items = []
    for c in tree:
        if c['id'] not in picked:
            continue
        item: dict[str, Any] = {'id': c['id'], 'name': c['name'], 'parent_id': c['parent_id'], 'depth': c['depth'],
                                'count': direct.get(c['id'], 0), 'subtree_count': subtree.get(c['id'], 0),
                                'owner': c['owner']}
        if c['id'] not in matches:
            item['context'] = True
        items.append(item)
    return items, len(keep | chain)


def _in_collection(tree: list[dict], scoped: list[dict[str, Any]], selected: str, include_sub: bool) -> list[dict[str, Any]]:
    """Sigils of the ``collection`` query value: one collection (and below it), or ``__none__``."""
    if selected == UNCOLLECTED:
        return [s for s in scoped if s['collection'] is None]
    collection_id = _parse_id(selected)
    parent = _parent_map(tree)
    if collection_id not in parent:  # unknown or not viewable: nothing, and nothing leaks
        return []
    wanted = {cid for cid in parent if collection_id in (_chain(parent, cid) if include_sub else {cid})}
    return [s for s in scoped if s['collection'] and s['collection']['id'] in wanted]


def _of_team(scoped: list[dict[str, Any]], who: Principal, text: str) -> list[dict[str, Any]]:
    """Sigils team-owned by team ``text``; nothing unless the actor is a member of that team."""
    team_id = _parse_id(text)
    if team_id is None or team_id not in who.team_ids:
        return []
    return [s for s in scoped if s['access']['owner_team'] and s['access']['owner_team']['id'] == team_id]
