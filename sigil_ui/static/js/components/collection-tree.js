import { h } from '../dom.js';
import { icon } from './icons.js';

/** The "Find a collection" box appears above this many collections. */
export const FILTER_MIN = 8;

const keyOf = (owner) => `${owner.type}:${owner.id}`;

/** Nested nodes ({...item, children}) from the flat, tree-ordered list the API returns. A parent missing from the list makes its child a root. */
export function buildTree(items) {
  const nodes = new Map(items.map((item) => [item.id, { ...item, children: [] }]));
  const roots = [];
  for (const node of nodes.values()) {
    const parent = nodes.get(node.parent_id);
    (parent ? parent.children : roots).push(node);
  }
  return roots;
}

const isSelected = (node, selectedId) => String(node.id) === String(selectedId);
const containsSelected = (node, selectedId) => isSelected(node, selectedId) || node.children.some((child) => containsSelected(child, selectedId));

/** Ids the user opened by hand. Kept across re-renders so picking an item does not close the branch they opened. */
const opened = new Set();

/**
 * Collapsible tree. renderItem(node, {selected}) returns the row's control (a button or a link); the tree adds the
 * expand toggle and the indent (--depth). Branches that hold the selection, filter matches (context rows) and
 * branches the user opened start open.
 */
export function renderTree(roots, { selectedId = null, renderItem }) {
  return h('ul', { class: 'coll-tree' }, roots.map((node) => treeItem(node, 0, selectedId, renderItem)));
}

function treeItem(node, depth, selectedId, renderItem) {
  const hasChildren = node.children.length > 0;
  const expanded = node.context || node.children.some((child) => containsSelected(child, selectedId)) || opened.has(node.id);
  const toggle = hasChildren
    ? h('button', { type: 'button', class: 'coll-toggle', 'aria-expanded': String(expanded), 'aria-label': `${expanded ? 'Collapse' : 'Expand'} ${node.name}`,
        onclick: () => setOpen(!group.hidden) }, icon('chevron-right', { size: 12 }))
    : h('span', { class: 'coll-toggle coll-toggle-gap', 'aria-hidden': 'true' });
  const group = hasChildren && h('ul', { class: 'coll-tree', role: 'group', hidden: !expanded },
    node.children.map((child) => treeItem(child, depth + 1, selectedId, renderItem)));
  function setOpen(open) {
    group.hidden = !open;
    if (open) opened.add(node.id); else opened.delete(node.id);
    toggle.setAttribute('aria-expanded', String(open));
    toggle.setAttribute('aria-label', `${open ? 'Collapse' : 'Expand'} ${node.name}`);
  }
  const row = h('div', { class: 'coll-row' }, toggle, renderItem(node, { selected: isSelected(node, selectedId) }));
  row.style.setProperty('--depth', depth);
  return h('li', { class: 'coll-item' }, row, group);
}

/**
 * The tree, split under one heading per owner when the list spans more than one owner (me, each team).
 * The API lists them in tree order, so each owner's subset keeps its order.
 */
export function renderCollections(items, { selectedId = null, renderItem }) {
  const owners = new Map(items.map((item) => [keyOf(item.owner), item.owner]));
  if (owners.size <= 1) return renderTree(buildTree(items), { selectedId, renderItem });
  return [...owners].map(([key, owner]) => h('div', { class: 'coll-owner' },
    h('h3', {}, owner.name),
    renderTree(buildTree(items.filter((item) => keyOf(item.owner) === key)), { selectedId, renderItem })));
}

/**
 * "Find a collection" box for long lists. onSubmit(text) runs on Enter, the button, or when the native clear (x) empties it;
 * the caller refetches with the cq filter. Returns null when the list is short and no filter is active.
 */
export function collectionFilter({ query = '', total, shown, onSubmit }) {
  if (total <= FILTER_MIN && !query) return null;
  const input = h('input', { type: 'search', 'aria-label': 'Find a collection', placeholder: 'Find a collection', value: query,
    onsearch: () => { if (!input.value) onSubmit(''); } });
  return h('form', { class: 'coll-filter', role: 'search',
    onsubmit: (event) => { event.preventDefault(); onSubmit(input.value.trim()); } },
    h('div', { class: 'coll-filter-row' },
      input,
      h('button', { type: 'submit', class: 'btn-quiet btn-icon', 'aria-label': 'Find a collection' }, icon('search'))),
    shown < total && h('p', { class: 'help' }, `Showing ${shown} of ${total}. Filter to find more.`));
}
