import { plural } from '../../components/format.js';
import { colorFor, paletteColor } from '../../components/node-color.js';

export const DEP_PREFIX = 'dep:';
export const ARG_PREFIX = 'arg:';
const ARG_PORT = { id: 'args', label: 'arguments', kind: 'arg' };
const argId = (key, index) => `${ARG_PREFIX}${key}:${index}`;

/** `arg:<command key>:<index>` -> {key, index}; null for any other node id. */
export function parseArgId(id) {
  if (!id?.startsWith(ARG_PREFIX)) return null;
  const at = id.lastIndexOf(':');
  return { key: id.slice(ARG_PREFIX.length, at), index: Number(id.slice(at + 1)) };
}

const PORTS = {
  command: {
    in: [{ id: 'parent', label: 'parent', kind: 'tree' }],
    out: [{ id: 'children', label: 'subcommands', kind: 'tree' }, { id: 'inherit', label: 'inherits', kind: 'inherit' }],
  },
  root: { in: [], out: [{ id: 'children', label: 'subcommands', kind: 'tree' }, { id: 'inherit', label: 'inherits', kind: 'inherit' }] },
  dependency: { in: [{ id: 'inherited-by', label: 'inherited by', kind: 'inherit' }], out: [] },
};

/**
 * One colour per parent: all subcommands of a command share it, as do the edges to them.
 * Groups are numbered in command order, so neighbouring groups differ until the palette runs out.
 */
function groupColors(draft) {
  const colors = new Map();
  for (const key of Object.keys(draft.commands)) {
    const parent = draft.parentOf(key);
    if (parent && draft.commands[parent] && !colors.has(parent)) colors.set(parent, paletteColor(colors.size));
  }
  return colors;
}

const withArgsPort = (ports, showArgs) => (showArgs ? { ...ports, out: [...ports.out, ARG_PORT] } : ports);

function argLabel(item) {
  if (item.kind === 'group' || item.kind === 'mutex') return item.title || (item.kind === 'mutex' ? 'mutually exclusive group' : 'group');
  return [item.name].flat().filter(Boolean).join(', ') || '(unnamed)';
}

function argumentNode(item, key, index) {
  const nested = item.kind === 'group' || item.kind === 'mutex';
  const lines = nested ? [`${(item.args ?? []).length} inside`] : [item.help, item.type && `type ${item.type}`, item.required && 'required'].filter(Boolean);
  return { id: argId(key, index), title: argLabel(item), kind: 'argument', color: 'var(--muted)', badges: nested ? [item.kind] : [],
    lines, ports: { in: [{ id: 'owner', label: 'of', kind: 'arg' }], out: [] } };
}

function commandNode(draft, key, groups, showArgs) {
  const def = draft.def(key);
  const argCount = Array.isArray(def.args) ? def.args.length : 0;
  const badges = [];
  if (def.default) badges.push('default');
  if (def.load === false) badges.push('unloaded');
  if (key !== 'root' && (!def.parent || !draft.commands[def.parent])) badges.push('orphan');
  const lines = [];
  if (def.name !== key) lines.push(`key: ${key}`);
  if (def.script) lines.push(`script: ${def.script}`);
  lines.push(plural(argCount, 'argument'));
  return {
    id: key, title: def.name ?? key, kind: key === 'root' ? 'root' : 'command', badges, lines,
    color: groups.get(draft.parentOf(key)),
    dim: def.load === false, ports: withArgsPort(key === 'root' ? PORTS.root : PORTS.command, showArgs),
  };
}

function dependencyNode(name, declared) {
  return {
    id: DEP_PREFIX + name, title: name, kind: 'dependency', ghost: true, color: colorFor(name),
    badges: declared ? [] : ['not in depends'],
    lines: ['another sigil', 'inherit its root arguments'], ports: PORTS.dependency,
  };
}

/** Commands become nodes (tree edges), declared dependencies become ghost nodes (inherit edges). */
export function buildCommandGraph(draft, { showArgs = false } = {}) {
  const keys = Object.keys(draft.commands);
  const groups = groupColors(draft);
  const nodes = keys.map((key) => commandNode(draft, key, groups, showArgs));
  const edges = [];
  const declared = new Set(draft.dependencies());
  const depNames = new Set(declared);
  for (const key of keys) {
    const def = draft.def(key);
    if (def.parent && draft.commands[def.parent]) {
      edges.push({ id: `tree:${key}`, kind: 'tree', color: groups.get(def.parent), from: { node: def.parent, port: 'children' }, to: { node: key, port: 'parent' } });
    }
    if (showArgs) {
      (Array.isArray(def.args) ? def.args : []).forEach((item, index) => {
        nodes.push(argumentNode(item, key, index));
        edges.push({ id: `argedge:${key}:${index}`, kind: 'arg', color: 'var(--muted)', from: { node: key, port: 'args' }, to: { node: argId(key, index), port: 'owner' } });
      });
    }
    for (const name of def.inherit ?? []) {
      depNames.add(name);
      edges.push({ id: `inherit:${key}:${name}`, kind: 'inherit', color: colorFor(name), error: !declared.has(name),
        from: { node: key, port: 'inherit' }, to: { node: DEP_PREFIX + name, port: 'inherited-by' } });
    }
  }
  depNames.forEach((name) => nodes.push(dependencyNode(name, declared.has(name))));
  return { nodes, edges };
}

/** null when the connection is fine, otherwise the reason it is not. */
export function connectionProblem(draft, { from, to, kind }) {
  if (kind === 'arg') return 'Arguments belong to the command they are listed under; reorder them in the inspector.';
  if (kind === 'tree') {
    if (to.node === 'root') return 'The root command has no parent.';
    if (from.node === to.node) return 'A command cannot be its own parent.';
    if (draft.parentOf(to.node) === from.node) return 'Already connected.';
    if (draft.isDescendant(from.node, to.node)) return 'That would make a command its own ancestor.';
  }
  if (kind === 'inherit' && (draft.def(from.node)?.inherit ?? []).includes(to.node.slice(DEP_PREFIX.length))) {
    return 'Already inherited.';
  }
  return null;
}
