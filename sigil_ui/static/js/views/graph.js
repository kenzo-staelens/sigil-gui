import { api } from '../api.js';
import { colorFor } from '../components/node-color.js';
import { NodeEditor } from '../components/node-editor.js';
import { confirmDialog } from '../components/dialog.js';
import { createSigilFlow } from '../components/create-sigil-flow.js';
import { plural } from '../components/format.js';
import { icon } from '../components/icons.js';
import { toast, toastError } from '../components/toast.js';
import { h, setChildren } from '../dom.js';
import { navigate } from '../router.js';
import { session } from '../session.js';

const MISSING_PREFIX = 'missing:';
const PORT_IN = { id: 'requires', label: 'depends on', kind: 'dep' };
const PORT_OUT = { id: 'provides', label: 'provides', kind: 'dep' };

/** Dependency edge: provider (out) -> dependant (in). */
function toGraph(data) {
  const cyclic = new Set();
  (data.cycle ?? []).forEach((name, i, all) => i && cyclic.add(`${all[i - 1]}>${name}`));
  const nodes = data.nodes.map((s) => ({
    id: s.name, title: s.name, kind: 'sigil', color: colorFor(s.name), badges: s.version ? [`v${s.version}`] : [],
    lines: s.broken ? ['unreadable'] : [s.description || 'No description', plural(s.commands, 'command')],
    ports: { in: [PORT_IN], out: [PORT_OUT] },
  }));
  data.missing.forEach((name) => nodes.push({
    id: MISSING_PREFIX + name, title: name, kind: 'missing', ghost: true, badges: ['missing'],
    lines: ['Referenced but not in the repository'], ports: { in: [], out: [PORT_OUT] },
  }));
  const edges = data.edges.map((e) => ({
    id: `${e.from}>${e.to}`, kind: 'dep', color: e.missing ? undefined : colorFor(e.to), error: cyclic.has(`${e.from}>${e.to}`),
    from: { node: e.missing ? MISSING_PREFIX + e.to : e.to, port: PORT_OUT.id },
    to: { node: e.from, port: PORT_IN.id },
  }));
  return { nodes, edges };
}

/** Change one sigil's `depends` list through the normal save path (revision checked). */
async function editDependencies(name, edit) {
  const current = await api.getSigil(name);
  const manifest = current.manifest;
  const depends = edit([...(manifest.depends ?? [])]);
  manifest.depends = depends;
  await api.saveSigil(name, { manifest, commands: current.commands, scripts: current.scripts }, current.revision);
}

const dependencyName = (entry) => (typeof entry === 'string' ? entry : entry?.name);

export async function mount(container, { query = {} } = {}) {
  const focus = query.sigil || null; // null: the whole graph (only reachable by URL)
  let showAll = query.all === '1'; // #/graph?sigil=x&all=1 opens with everything shown
  const side = h('div', { class: 'pane-side' });
  const banner = h('div', { class: 'banner banner-error', hidden: true, role: 'alert' });
  const stage = h('div', { class: 'pane-main' });
  const backLink = focus && h('a', { href: `#/sigil/${encodeURIComponent(focus)}`, class: 'back muted' }, `← ${focus}`);
  const title = h('h1', {});
  const lede = h('p', { class: 'lede' });
  const toggle = focus && h('button', { type: 'button', 'aria-pressed': 'false', onclick: () => { showAll = !showAll; load(); } }, 'Show everything');
  const empty = h('div', { class: 'page narrow', hidden: true });
  const split = h('div', { class: 'split' }, stage, side);
  let data = { nodes: [], edges: [], missing: [], cycle: null };

  const editor = new NodeEditor(stage, {
    storageKey: focus ? `repository-focus-${focus}` : 'repository',
    canConnect: ({ from, to }) => {
      const provider = from.node.replace(MISSING_PREFIX, '');
      if (provider === to.node) return 'A sigil cannot depend on itself.';
      if (data.edges.some((e) => e.from === to.node && e.to === provider)) return `${to.node} already depends on ${provider}.`;
      return null;
    },
    onConnect: ({ from, to }) => change(to.node, (deps) => [...deps, from.node.replace(MISSING_PREFIX, '')], 'Dependency added'),
    onDelete: (sel) => removeEdge(sel),
    onSelect: () => renderSide(),
    onActivate: (id) => !id.startsWith(MISSING_PREFIX) && navigate(`#/sigil/${encodeURIComponent(id)}`),
    onReject: (reason) => toast(reason, 'error'),
  });

  async function change(name, edit, message) {
    try { await editDependencies(name, edit); toast(message, 'success'); } catch (e) { toastError(e); }
    await load();
  }

  async function removeEdge(sel) {
    if (sel?.type !== 'edge') return;
    const [from, to] = sel.id.split('>'); // edge ids are "<dependant>><provider>", see toGraph
    const ok = await confirmDialog(`Remove "${to}" from the dependencies of "${from}"?`, { confirmLabel: 'Remove', danger: true });
    if (ok) await change(from, (deps) => deps.filter((d) => dependencyName(d) !== to), 'Dependency removed');
  }

  function renderSide() {
    const sel = editor.selection;
    if (sel?.type === 'node') return setChildren(side, sigilPanel(sel.id), legend());
    setChildren(side,
      h('h2', {}, 'Dependency graph'),
      h('p', { class: 'muted' }, 'Drag to add a dependency. Del removes the selected line.'),
      legend());
  }

  function legend() {
    return h('ul', { class: 'graph-legend', 'aria-label': 'Legend' },
      focus && h('li', {}, h('i', { class: 'lg-focus' }), 'Focus sigil'),
      h('li', {}, h('i', {}), 'Sigil (line points from provider to dependant)'),
      h('li', {}, h('i', { class: 'lg-missing' }), 'Missing: referenced, not in the repository'),
      h('li', {}, h('i', { class: 'lg-cycle' }), 'Red line: circular dependency'));
  }

  function sigilPanel(id) {
    if (id.startsWith(MISSING_PREFIX)) {
      const name = id.slice(MISSING_PREFIX.length);
      return h('div', { class: 'form' }, h('h2', {}, name), h('span', { class: 'chip chip-warn' }, 'missing'),
        h('p', { class: 'muted' }, 'Depended on, but no sigil has this root command.'),
        session.can_create && h('button', { type: 'button', class: 'btn-primary', onclick: () => createSigilFlow(name) }, `Create "${name}"`));
    }
    const sigil = data.nodes.find((s) => s.name === id);
    const dependants = data.edges.filter((e) => e.to === id).map((e) => e.from);
    const list = (names) => (names.length ? names.join(', ') : 'none');
    return h('div', { class: 'form' }, h('h2', {}, id),
      sigil.description && h('p', {}, sigil.description),
      h('dl', {}, h('dt', { class: 'muted' }, 'Depends on'), h('dd', {}, list(sigil.depends)),
        h('dt', { class: 'muted' }, 'Required by'), h('dd', {}, list(dependants))),
      h('a', { class: 'btn btn-primary', href: `#/sigil/${encodeURIComponent(id)}` }, 'Open editor'));
  }

  function renderHead(shown, total) {
    const name = focus ?? '';
    title.textContent = focus ? `Dependencies of ${name}` : 'Dependency graph';
    lede.textContent = !focus ? ''
      : showAll ? `All ${plural(total, 'sigil')}.`
        : `${shown} of ${plural(total, 'sigil')}.`;
    lede.hidden = !focus;
    toggle?.setAttribute('aria-pressed', String(showAll));
    if (toggle) toggle.textContent = showAll ? 'Show only related' : 'Show everything';
  }

  function renderMessage(...children) {
    setChildren(empty, ...children);
    empty.hidden = false;
    split.hidden = true;
  }

  async function load() {
    try {
      const payload = await (focus && !showAll ? api.graph(focus) : api.graph());
      // 404 for an unknown or hidden focus; with showAll the full graph may not hold it
      if (focus && !payload.nodes.some((s) => s.name === focus)) return renderUnknown();
      data = payload;
      empty.hidden = true;
      split.hidden = false;
      editor.setGraph(toGraph(data));
      banner.hidden = !data.cycle;
      banner.textContent = data.cycle ? `Circular dependency: ${data.cycle.join(' → ')}` : '';
      renderHead(data.nodes.length, data.total);
      if (focus && data.nodes.length === 1 && !data.missing.length && !showAll) renderIsolated();
      else requestAnimationFrame(() => { editor.fit(); markFocus(); });
      renderSide();
    } catch (e) {
      if (e.status === 404) renderUnknown(); else toastError(e);
    }
  }

  function markFocus() {
    if (focus) stage.querySelector(`.ne-node[data-id="${CSS.escape(focus)}"]`)?.classList.add('graph-focus');
  }

  function renderUnknown() {
    title.textContent = `Dependencies of ${focus}`;
    lede.textContent = '';
    toggle.hidden = true;
    backLink.hidden = true;
    renderMessage(h('h2', {}, 'Sigil not found'),
      h('p', { class: 'muted' }, `There is no sigil called "${focus}", or you cannot see it.`),
      h('a', { href: '#/' }, '← Back to the sigils'));
  }

  function renderIsolated() {
    const href = `#/sigil/${encodeURIComponent(focus)}`;
    renderMessage(h('h2', {}, 'No dependencies yet'),
      h('a', { class: 'btn', href }, `Open ${focus}`));
  }

  container.append(h('div', { class: 'full-page' },
    h('div', { class: 'page-head', style: 'padding: 16px 24px 0; margin: 0' },
      h('div', {}, backLink, title, lede, banner),
      h('div', { class: 'page-actions' }, toggle, session.can_create && h('button', { type: 'button', class: 'btn-primary', onclick: () => createSigilFlow() }, icon('plus'), 'New sigil'))),
    split, empty));
  await load();
  return {};
}
