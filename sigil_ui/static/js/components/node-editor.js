import { h } from '../dom.js';
import { computeLayout } from './node-layout.js';
import { nodePositions } from './node-positions.js';

const SVG = 'http://www.w3.org/2000/svg';
const MIN_ZOOM = 0.3;
const MAX_ZOOM = 2;
const NUDGE = 10;
const FIT_PADDING = 60;
const AUTO_LAYOUT = 'Auto layout';
const HINT = 'Drag background to pan, scroll to zoom · Drag from a port to connect · Right-click to add a command · Del removes the selection';

const svg = (tag, attrs = {}) => {
  const el = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  return el;
};
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
/** 16px line icon for a toolbar button (stroke = currentColor, so it follows the theme). */
const icon = (...parts) => {
  const el = svg('svg', { class: 'ne-icon', viewBox: '0 0 16 16', fill: 'none', stroke: 'currentColor', 'stroke-width': '1.5',
    'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true', focusable: 'false' });
  el.append(...parts);
  return el;
};

/**
 * Generic node editor (pan/zoom canvas, draggable nodes, typed ports, edges).
 *
 * graph = {
 *   nodes: [{id, title, kind, lines?: string[], badges?: string[], ghost?: bool, dim?: bool, color?: css colour,
 *            ports: {in: [{id, label, kind}], out: [{id, label, kind}]}, pos?: {x, y}}],
 *   edges: [{id, kind, from: {node, port}, to: {node, port}, error?: bool, color?: css colour}],
 * }
 * Edges always run from an `out` port to an `in` port.
 * The editor never mutates the graph: it reports intent via callbacks and the owner calls setGraph again.
 */
export class NodeEditor {
  constructor(container, options = {}) {
    // storageKey; canConnect(candidate) -> null | reason; onConnect(candidate); onDelete(selection);
    // onSelect(selection|null); onActivate(nodeId); onCreate(worldPos); onReject(reason);
    // onDropEmpty({origin: {ref, side, kind}, at}) when a connection is dragged onto empty canvas
    this.options = options;
    this.graph = { nodes: [], edges: [] };
    this.positions = nodePositions.load(options.storageKey ?? 'default');
    this.view = { x: 40, y: 40, zoom: 1 };
    this.selection = null;
    this.nodeEls = new Map();
    this.edgeEls = new Map();
    this.drag = null;
    this.readOnly = false; // view only: no connecting, creating or deleting
    this.#build(container);
  }

  // ---- public API ------------------------------------------------------
  setGraph(graph) {
    this.graph = graph;
    for (const node of graph.nodes) if (node.pos && !this.positions.has(node.id)) this.positions.set(node.id, node.pos);
    this.#renderNodes();
    // a hidden canvas (inactive tab) has no measurable nodes; refresh() lays out once it is shown
    if (this.viewport.clientWidth > 0) this.#layoutMissing();
    else this.#placeNodes();
    this.#renderEdges();
    if (this.selection && !this.#exists(this.selection)) this.selection = null;
    this.#applySelection();
  }

  #layoutMissing() {
    const missing = this.graph.nodes.filter((n) => !this.positions.has(n.id)).map((n) => n.id);
    if (missing.length) this.autoLayout(missing.length === this.graph.nodes.length ? undefined : missing);
  }

  autoLayout(onlyIds) {
    const ids = this.graph.nodes.map((n) => n.id);
    const sizes = new Map(ids.map((id) => [id, this.#sizeOf(id)]));
    const computed = computeLayout(ids, this.graph.edges, sizes);
    for (const [id, pos] of computed) if (!onlyIds || onlyIds.includes(id)) this.positions.set(id, pos);
    this.#persist();
    this.#placeNodes();
    this.#renderEdges();
  }

  /** Re-measure after the canvas became visible (it has no size while its tab is hidden). */
  refresh() {
    this.#layoutMissing();
    this.#renderEdges();
  }

  fit() {
    const nodes = this.graph.nodes;
    const box = this.viewport.getBoundingClientRect();
    if (!nodes.length || !box.width) return;
    const rects = nodes.map((n) => ({ ...this.positions.get(n.id), ...this.#sizeOf(n.id) }));
    const minX = Math.min(...rects.map((r) => r.x));
    const minY = Math.min(...rects.map((r) => r.y));
    const maxX = Math.max(...rects.map((r) => r.x + r.width));
    const maxY = Math.max(...rects.map((r) => r.y + r.height));
    const zoom = clamp(Math.min((box.width - 2 * FIT_PADDING) / (maxX - minX), (box.height - 2 * FIT_PADDING) / (maxY - minY), 1), MIN_ZOOM, 1);
    this.#setView({
      zoom,
      x: (box.width - (maxX - minX) * zoom) / 2 - minX * zoom,
      y: (box.height - (maxY - minY) * zoom) / 2 - minY * zoom,
    });
  }

  /** Pan (keeping the zoom) so a node sits in the middle of the canvas. */
  focusNode(id) {
    const pos = this.positions.get(id);
    const box = this.viewport.getBoundingClientRect();
    if (!pos || !box.width) return;
    const { width, height } = this.#sizeOf(id);
    const { zoom } = this.view;
    this.#setView({ zoom, x: box.width / 2 - (pos.x + width / 2) * zoom, y: box.height / 2 - (pos.y + height / 2) * zoom });
  }

  select(selection) {
    const same = selection?.type === this.selection?.type && selection?.id === this.selection?.id;
    if (same) return;
    this.selection = selection;
    this.#applySelection();
    this.options.onSelect?.(selection);
  }

  positionOf(id) {
    return this.positions.get(id);
  }

  centerWorldPoint() {
    const box = this.viewport.getBoundingClientRect();
    return this.#toWorld(box.left + box.width / 2, box.top + box.height / 2);
  }

  // ---- construction ----------------------------------------------------
  #build(container) {
    this.edgeLayer = svg('svg', { class: 'ne-edges', 'aria-hidden': 'true' });
    this.world = h('div', { class: 'ne-world' }, this.edgeLayer);
    this.viewport = h('div', { class: 'ne-viewport', tabindex: 0, role: 'application',
      'aria-label': 'Node editor. Tab between nodes, arrow keys move the selected node, Delete removes the selection.' }, this.world);
    this.root = h('div', { class: 'ne' }, this.viewport, this.#controls(), h('div', { class: 'ne-hint', title: HINT }, HINT));
    container.append(this.root);
    const v = this.viewport;
    v.addEventListener('pointerdown', (e) => this.#onPointerDown(e));
    v.addEventListener('pointermove', (e) => this.#onPointerMove(e));
    v.addEventListener('pointerup', (e) => this.#onPointerUp(e));
    v.addEventListener('pointercancel', () => this.#endDrag());
    v.addEventListener('wheel', (e) => this.#onWheel(e), { passive: false });
    v.addEventListener('keydown', (e) => this.#onKeyDown(e));
    v.addEventListener('focusin', (e) => this.#onFocusIn(e));
    v.addEventListener('contextmenu', (e) => this.#onContextMenu(e));
    this.#setView(this.view);
  }

  /** Add an extra control (e.g. a toggle) to the canvas control cluster. */
  addControl(el) {
    this.controls.append(el);
  }

  /**
   * Top-right cluster, in order: Auto layout, zoom (+, −, Fit); addControl() appends extras such as Show arguments after them.
   * Read-only keeps this whole cluster usable (view-only actions), see `.ne-controls` in views/sigil/index.js.
   */
  #controls() {
    const button = (label, content, onclick) => h('button', { type: 'button', 'aria-label': label, title: label, onclick }, content);
    const zoomBy = (factor) => () => this.#zoomAt(factor, ...this.#viewportCenter());
    const treeIcon = icon(svg('rect', { x: 5.5, y: 1.5, width: 5, height: 3, rx: 0.5 }),
      svg('rect', { x: 1.5, y: 11.5, width: 5, height: 3, rx: 0.5 }),
      svg('rect', { x: 9.5, y: 11.5, width: 5, height: 3, rx: 0.5 }),
      svg('path', { d: 'M8 4.5v3.5M3.5 11.5V8h9v3.5' }));
    this.controls = h('div', { class: 'ne-controls', role: 'toolbar', 'aria-label': 'Canvas controls' },
      button(AUTO_LAYOUT, treeIcon, () => this.autoLayout()),
      button('Zoom in', '+', zoomBy(1.2)),
      button('Zoom out', '−', zoomBy(1 / 1.2)),
      button('Fit', icon(svg('path', { d: 'M2 6V2h4M10 2h4v4M14 10v4h-4M6 14H2v-4' })), () => this.fit()));
    return this.controls;
  }

  // ---- rendering -------------------------------------------------------
  #renderNodes() {
    for (const el of this.nodeEls.values()) el.remove();
    this.nodeEls.clear();
    for (const node of this.graph.nodes) {
      const el = this.#nodeElement(node);
      this.nodeEls.set(node.id, el);
      this.world.append(el);
    }
    this.#placeNodes();
  }

  #portElement(node, port, side) {
    return h('div', { class: `ne-port-row ne-port-row-${side}` },
      side === 'out' && h('span', { class: 'ne-port-label' }, port.label),
      h('span', { class: `ne-port ne-kind-${port.kind}`, 'data-node': node.id, 'data-port': port.id, 'data-side': side,
        'data-kind': port.kind }),
      side === 'in' && h('span', { class: 'ne-port-label' }, port.label));
  }

  #nodeElement(node) {
    const ports = node.ports ?? {};
    return h('div', {
      class: `ne-node ne-node-${node.kind ?? 'default'}${node.ghost ? ' ne-ghost' : ''}${node.dim ? ' ne-dim' : ''}`,
      tabindex: 0, role: 'button', 'data-id': node.id,
      style: node.color && `--node-color: ${node.color}`,
      'aria-label': `${node.title}${node.badges?.length ? `, ${node.badges.join(', ')}` : ''}`,
    },
      h('div', { class: 'ne-node-header' }, h('span', { class: 'ne-node-title' }, node.title),
        (node.badges ?? []).map((b) => h('span', { class: 'chip' }, b))),
      (node.lines ?? []).length > 0 && h('div', { class: 'ne-node-body' }, node.lines.map((l) => h('div', {}, l))),
      h('div', { class: 'ne-ports' },
        h('div', { class: 'ne-ports-col' }, (ports.in ?? []).map((p) => this.#portElement(node, p, 'in'))),
        h('div', { class: 'ne-ports-col' }, (ports.out ?? []).map((p) => this.#portElement(node, p, 'out')))));
  }

  #placeNodes() {
    for (const [id, el] of this.nodeEls) {
      const pos = this.positions.get(id) ?? { x: 0, y: 0 };
      el.style.transform = `translate(${pos.x}px, ${pos.y}px)`;
    }
  }

  #sizeOf(id) {
    const el = this.nodeEls.get(id);
    return { width: el?.offsetWidth || 220, height: el?.offsetHeight || 90 };
  }

  #portCenter(ref, side) {
    const selector = `.ne-port[data-node="${CSS.escape(ref.node)}"][data-port="${CSS.escape(ref.port)}"][data-side="${side}"]`;
    const port = this.nodeEls.get(ref.node)?.querySelector(selector);
    if (!port) return null;
    const rect = port.getBoundingClientRect();
    return this.#toWorld(rect.left + rect.width / 2, rect.top + rect.height / 2);
  }

  static curve(a, b) {
    const dx = Math.max(40, Math.abs(b.x - a.x) / 2);
    return `M ${a.x} ${a.y} C ${a.x + dx} ${a.y}, ${b.x - dx} ${b.y}, ${b.x} ${b.y}`;
  }

  #renderEdges() {
    this.edgeLayer.replaceChildren();
    this.edgeEls.clear();
    for (const edge of this.graph.edges) {
      const a = this.#portCenter(edge.from, 'out');
      const b = this.#portCenter(edge.to, 'in');
      if (!a || !b) continue;
      const d = NodeEditor.curve(a, b);
      const visible = svg('path', { class: `ne-edge ne-kind-${edge.kind}${edge.error ? ' ne-edge-error' : ''}`, d });
      if (edge.color) visible.style.stroke = edge.color;
      const hit = svg('path', { class: 'ne-edge-hit', d, 'data-edge': edge.id });
      this.edgeLayer.append(visible, hit);
      this.edgeEls.set(edge.id, { visible, hit });
    }
    this.#applySelection();
  }

  /** Emphasise a path (e.g. root to the selected command); everything else recedes. Empty sets clear it. */
  setTrace({ nodes = [], edges = [] } = {}) {
    this.trace = { nodes: new Set(nodes), edges: new Set(edges) };
    this.#applySelection();
  }

  #applySelection() {
    const sel = this.selection;
    const trace = this.trace ?? { nodes: new Set(), edges: new Set() };
    const tracing = trace.nodes.size > 0;
    this.viewport.classList.toggle('ne-tracing', tracing);
    for (const [id, el] of this.nodeEls) el.classList.toggle('ne-trace', trace.nodes.has(id));
    for (const [id, { visible }] of this.edgeEls) visible.classList.toggle('ne-trace', trace.edges.has(id));
    for (const [id, el] of this.nodeEls) el.classList.toggle('ne-selected', sel?.type === 'node' && sel.id === id);
    for (const [id, { visible }] of this.edgeEls) visible.classList.toggle('ne-selected', sel?.type === 'edge' && sel.id === id);
  }

  #exists(sel) {
    return sel.type === 'node' ? this.nodeEls.has(sel.id) : this.edgeEls.has(sel.id);
  }

  // ---- coordinates -----------------------------------------------------
  #toWorld(clientX, clientY) {
    const box = this.viewport.getBoundingClientRect();
    return { x: (clientX - box.left - this.view.x) / this.view.zoom, y: (clientY - box.top - this.view.y) / this.view.zoom };
  }

  #viewportCenter() {
    const box = this.viewport.getBoundingClientRect();
    return [box.left + box.width / 2, box.top + box.height / 2];
  }

  #setView(view) {
    this.view = view;
    this.world.style.transform = `translate(${view.x}px, ${view.y}px) scale(${view.zoom})`;
    this.viewport.style.setProperty('--ne-x', `${view.x}px`);
    this.viewport.style.setProperty('--ne-y', `${view.y}px`);
    this.viewport.style.setProperty('--ne-zoom', view.zoom);
  }

  #zoomAt(factor, clientX, clientY) {
    const zoom = clamp(this.view.zoom * factor, MIN_ZOOM, MAX_ZOOM);
    const box = this.viewport.getBoundingClientRect();
    const px = clientX - box.left;
    const py = clientY - box.top;
    const ratio = zoom / this.view.zoom;
    this.#setView({ zoom, x: px - (px - this.view.x) * ratio, y: py - (py - this.view.y) * ratio });
  }

  // ---- interaction -----------------------------------------------------
  #onWheel(event) {
    event.preventDefault();
    this.#zoomAt(Math.exp(-event.deltaY * 0.0015), event.clientX, event.clientY);
  }

  #onPointerDown(event) {
    if (event.button !== 0) return;
    const port = event.target.closest('.ne-port');
    const nodeEl = event.target.closest('.ne-node');
    const edgeId = event.target.closest('.ne-edge-hit')?.dataset.edge;
    this.viewport.setPointerCapture(event.pointerId);
    if (port) return this.readOnly ? undefined : this.#startConnect(event, port);
    if (nodeEl) {
      this.select({ type: 'node', id: nodeEl.dataset.id });
      const pos = this.positions.get(nodeEl.dataset.id) ?? { x: 0, y: 0 };
      this.drag = { type: 'move', id: nodeEl.dataset.id, startX: event.clientX, startY: event.clientY, origin: pos, moved: false };
      return;
    }
    if (edgeId) return this.select({ type: 'edge', id: edgeId });
    this.select(null);
    this.viewport.classList.add('ne-panning');
    this.drag = { type: 'pan', startX: event.clientX, startY: event.clientY, origin: { ...this.view } };
  }

  #onPointerMove(event) {
    const drag = this.drag;
    if (!drag) return;
    const dx = event.clientX - drag.startX;
    const dy = event.clientY - drag.startY;
    if (drag.type === 'pan') this.#setView({ ...drag.origin, x: drag.origin.x + dx, y: drag.origin.y + dy });
    if (drag.type === 'move') this.#moveNode(drag, dx, dy);
    if (drag.type === 'connect') this.#updateConnect(drag, event);
  }

  #moveNode(drag, dx, dy) {
    drag.moved ||= Math.hypot(dx, dy) > 3;
    if (!drag.moved) return;
    this.positions.set(drag.id, { x: drag.origin.x + dx / this.view.zoom, y: drag.origin.y + dy / this.view.zoom });
    this.#placeNodes();
    this.#renderEdges();
  }

  #onPointerUp(event) {
    const drag = this.drag;
    if (drag?.type === 'connect') this.#finishConnect(drag, event);
    if (drag?.type === 'move' && drag.moved) this.#persist();
    if (drag?.type === 'move' && !drag.moved) this.#registerClick(drag.id);
    this.#endDrag();
  }

  #endDrag() {
    this.drag?.preview?.remove();
    this.viewport.classList.remove('ne-panning', 'ne-connecting');
    this.root.querySelectorAll('.ne-valid').forEach((el) => el.classList.remove('ne-valid'));
    this.drag = null;
  }

  #refs(portEl) {
    const { node, port, side } = portEl.dataset;
    return { ref: { node, port }, side, kind: portEl.dataset.kind };
  }

  /** Normalise a drag between two ports into (out, in) or null when the sides don't fit. */
  #orient(a, b) {
    if (a.side === b.side || a.kind !== b.kind) return null;
    return a.side === 'out' ? { from: a.ref, to: b.ref, kind: a.kind } : { from: b.ref, to: a.ref, kind: a.kind };
  }

  #startConnect(event, portEl) {
    const origin = this.#refs(portEl);
    const preview = svg('path', { class: `ne-edge ne-preview ne-kind-${origin.kind}` });
    this.edgeLayer.append(preview);
    this.viewport.classList.add('ne-connecting');
    for (const el of this.world.querySelectorAll('.ne-port')) {
      const candidate = this.#orient(origin, this.#refs(el));
      if (candidate && !this.options.canConnect?.(candidate)) el.classList.add('ne-valid');
    }
    this.drag = { type: 'connect', origin, preview };
    this.#updateConnect(this.drag, event);
  }

  #updateConnect(drag, event) {
    const anchor = this.#portCenter(drag.origin.ref, drag.origin.side);
    const pointer = this.#toWorld(event.clientX, event.clientY);
    const [a, b] = drag.origin.side === 'out' ? [anchor, pointer] : [pointer, anchor];
    if (anchor) drag.preview.setAttribute('d', NodeEditor.curve(a, b));
  }

  #targetPort(event, origin) {
    const under = document.elementFromPoint(event.clientX, event.clientY);
    const direct = under?.closest('.ne-port');
    if (direct) return this.#refs(direct);
    const nodeEl = under?.closest('.ne-node');
    if (!nodeEl) return null;
    // dropped on a node body: take its first port that can legally accept this connection
    for (const el of nodeEl.querySelectorAll('.ne-port')) {
      const target = this.#refs(el);
      const candidate = this.#orient(origin, target);
      if (candidate && !this.options.canConnect?.(candidate)) return target;
    }
    return null;
  }

  #finishConnect(drag, event) {
    const target = this.#targetPort(event, drag.origin);
    if (!target) {
      const onNode = document.elementFromPoint(event.clientX, event.clientY)?.closest('.ne-node');
      if (!onNode) this.options.onDropEmpty?.({ origin: drag.origin, at: this.#toWorld(event.clientX, event.clientY) });
      return;
    }
    const candidate = this.#orient(drag.origin, target);
    if (!candidate) return this.options.onReject?.('Those ports cannot be connected.');
    const problem = this.options.canConnect?.(candidate);
    if (problem) return this.options.onReject?.(problem);
    this.options.onConnect?.(candidate);
  }

  #onKeyDown(event) {
    const sel = this.selection;
    if (!sel) return;
    if ((event.key === 'Delete' || event.key === 'Backspace') && !this.readOnly && !event.target.matches('input, textarea')) {
      event.preventDefault();
      this.options.onDelete?.(sel);
    }
    if (sel.type === 'node' && event.key.startsWith('Arrow')) {
      event.preventDefault();
      const delta = { ArrowLeft: [-NUDGE, 0], ArrowRight: [NUDGE, 0], ArrowUp: [0, -NUDGE], ArrowDown: [0, NUDGE] }[event.key];
      const pos = this.positions.get(sel.id);
      this.positions.set(sel.id, { x: pos.x + delta[0], y: pos.y + delta[1] });
      this.#placeNodes();
      this.#renderEdges();
      this.#persist();
    }
    if (sel.type === 'node' && event.key === 'Enter') this.options.onActivate?.(sel.id);
  }

  #onFocusIn(event) {
    const nodeEl = event.target.closest?.('.ne-node');
    if (nodeEl) this.select({ type: 'node', id: nodeEl.dataset.id });
  }

  /** Pointer capture retargets click events, so double clicks are detected by hand. */
  #registerClick(id) {
    const now = performance.now();
    const isDouble = this.lastClick?.id === id && now - this.lastClick.at < 350;
    this.lastClick = isDouble ? null : { id, at: now };
    if (isDouble) this.options.onActivate?.(id);
  }

  #onContextMenu(event) {
    if (this.readOnly || !this.options.onCreate || event.target.closest('.ne-node')) return;
    event.preventDefault();
    this.options.onCreate(this.#toWorld(event.clientX, event.clientY));
  }

  #persist() {
    nodePositions.save(this.options.storageKey ?? 'default', this.positions);
  }

  /** Remember where a node was placed by the owner (e.g. a freshly created one). */
  place(id, pos) {
    this.positions.set(id, pos);
    this.#persist();
  }
}
