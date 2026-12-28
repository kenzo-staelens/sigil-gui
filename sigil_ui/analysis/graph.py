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
    }
