from typing import Any


def _visit(
    node: str, trail: list[str], depends: dict[str, list[str]], done: set[str]
) -> list[str] | None:
    if node in trail:
        return [*trail[trail.index(node) :], node]
    if node in done:
        return None
    for dep in depends.get(node, []):
        if cycle := _visit(dep, [*trail, node], depends, done):
            return cycle
    done.add(node)
    return None


def find_cycle(depends: dict[str, list[str]]) -> list[str] | None:
    """Return one dependency cycle as a list of names, or None."""
    done: set[str] = set()
    for start in depends:
        if cycle := _visit(start, [], depends, done):
            return cycle
    return None


def build_graph(summaries: list[dict[str, Any]]) -> dict[str, Any]:
    """Nodes are sigils (ghosts for missing ones are the UI's job), edges are ``depends``."""
    known = {s['name'] for s in summaries}
    depends = {s['name']: s['depends'] for s in summaries}
    edges = [
        {'from': name, 'to': dep, 'missing': dep not in known}
        for name, deps in depends.items()
        for dep in deps
    ]
    return {
        'nodes': summaries,
        'edges': edges,
        'missing': sorted({e['to'] for e in edges if e['missing']}),
        'cycle': find_cycle(depends),
        'total': len(summaries),
    }


def _reach(start: str, next_of: dict[str, list[str]]) -> set[str]:
    """Names reachable from ``start`` following ``next_of`` (``start`` included)."""
    seen = {start}
    stack = [start]
    while stack:
        for n in next_of.get(stack.pop(), []):
            if n not in seen:
                seen.add(n)
                stack.append(n)
    return seen


def focus_graph(graph: dict[str, Any], name: str) -> dict[str, Any] | None:
    """``build_graph`` restricted to ``name``, its transitive dependencies and dependants.

    None when ``name`` is not a node. ``total`` keeps the size of the whole graph.
    """
    if not any(s['name'] == name for s in graph['nodes']):
        return None
    deps: dict[str, list[str]] = {}
    users: dict[str, list[str]] = {}
    for e in graph['edges']:
        deps.setdefault(e['from'], []).append(e['to'])
        users.setdefault(e['to'], []).append(e['from'])
    keep = _reach(name, deps) | _reach(name, users)
    cycle = graph['cycle']
    return {
        'nodes': [s for s in graph['nodes'] if s['name'] in keep],
        'edges': [e for e in graph['edges'] if e['from'] in keep and e['to'] in keep],
        'missing': [m for m in graph['missing'] if m in keep],
        'cycle': cycle if cycle and any(n in keep for n in cycle) else None,
        'total': graph['total'],
        'focus': name,
    }
