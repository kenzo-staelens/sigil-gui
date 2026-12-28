const X_GAP = 90;
const Y_GAP = 28;

/** Longest-path layer of every node; cycles are tolerated (back edges are ignored). */
function assignLayers(ids, edges) {
  const incoming = new Map(ids.map((id) => [id, []]));
  for (const e of edges) incoming.get(e.to.node)?.push(e.from.node);
  const layers = new Map();
  const visiting = new Set();
  const layerOf = (id) => {
    if (layers.has(id)) return layers.get(id);
    if (visiting.has(id)) return 0;
    visiting.add(id);
    const layer = Math.max(-1, ...(incoming.get(id) ?? []).map(layerOf)) + 1;
    visiting.delete(id);
    layers.set(id, layer);
    return layer;
  };
  ids.forEach(layerOf);
  return layers;
}

/** Order nodes within a layer by the average row of their predecessors (fewer crossings). */
function orderLayers(ids, edges, layers) {
  const byLayer = new Map();
  ids.forEach((id) => {
    const l = layers.get(id);
    byLayer.set(l, [...(byLayer.get(l) ?? []), id]);
  });
  const row = new Map();
  for (const l of [...byLayer.keys()].sort((a, b) => a - b)) {
    const members = byLayer.get(l);
    const score = (id) => {
      const parents = edges.filter((e) => e.to.node === id).map((e) => row.get(e.from.node)).filter((r) => r !== undefined);
      return parents.length ? parents.reduce((a, b) => a + b, 0) / parents.length : Infinity;
    };
    members.sort((a, b) => score(a) - score(b));
    members.forEach((id, i) => row.set(id, i));
  }
  return byLayer;
}

/** Left-to-right layered layout. sizes: Map id -> {width, height}. Returns Map id -> {x, y}. */
export function computeLayout(ids, edges, sizes) {
  const layers = assignLayers(ids, edges);
  const byLayer = orderLayers(ids, edges, layers);
  const positions = new Map();
  let x = 0;
  for (const l of [...byLayer.keys()].sort((a, b) => a - b)) {
    let y = 0;
    let width = 0;
    for (const id of byLayer.get(l)) {
      const size = sizes.get(id) ?? { width: 220, height: 90 };
      positions.set(id, { x, y });
      y += size.height + Y_GAP;
      width = Math.max(width, size.width);
    }
    x += width + X_GAP;
  }
  return positions;
}
