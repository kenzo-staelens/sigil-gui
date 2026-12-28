/** Pure helpers over the `/api/graph` payload. Edge `{from, to}` means `from` depends on `to`. */

/** Names reachable from `start` by repeatedly following `next(name) -> names` (start excluded). */
function reach(start, next) {
  const seen = new Set([start]);
  const queue = [start];
  while (queue.length) for (const n of next(queue.shift())) if (!seen.has(n)) { seen.add(n); queue.push(n); }
  seen.delete(start);
  return seen;
}

const index = (edges, key, value) => {
  const map = new Map();
  for (const e of edges) map.set(e[key], [...(map.get(e[key]) ?? []), e[value]]);
  return map;
};

/** Sigils that depend directly on `name`. */
export const usedBy = (data, name) => [...new Set(data.edges.filter((e) => e.to === name && e.from !== name).map((e) => e.from))];

/**
 * The sub-graph of `name`, its transitive dependencies and transitive dependants, or null when `name` is not a sigil.
 * O(V+E) per call; fine for thousands of sigils, the full payload is still fetched.
 */
export function focusSubgraph(data, name) {
  if (!data.nodes.some((s) => s.name === name)) return null;
  const deps = index(data.edges, 'from', 'to');
  const users = index(data.edges, 'to', 'from');
  const keep = new Set([name, ...reach(name, (n) => deps.get(n) ?? []), ...reach(name, (n) => users.get(n) ?? [])]);
  return {
    ...data,
    nodes: data.nodes.filter((s) => keep.has(s.name)),
    edges: data.edges.filter((e) => keep.has(e.from) && keep.has(e.to)),
    missing: data.missing.filter((m) => keep.has(m)),
    cycle: data.cycle?.some((n) => keep.has(n)) ? data.cycle : null,
  };
}
