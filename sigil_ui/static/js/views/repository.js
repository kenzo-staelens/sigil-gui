import { api } from '../api.js';
import { collectionsDialog } from '../components/collections-dialog.js';
import { collectionFilter, renderCollections } from '../components/collection-tree.js';
import { confirmDialog } from '../components/dialog.js';
import { forkSigil } from '../components/fork.js';
import { settingsDialog } from '../components/settings-dialog.js';
import { toast, toastError } from '../components/toast.js';
import { icon } from '../components/icons.js';
import { h, setChildren } from '../dom.js';
import { issueHref } from '../issues-api.js';
import { session } from '../session.js';
import { visibilityChip } from '../visibility.js';
import { createSigilFlow } from './create-sigil.js';

export const PER_PAGE = 20;
const MAX_DEPENDENCIES_SHOWN = 3;
export const UNCOLLECTED = '__none__'; // the "no collection" value in the search API
const href = (name) => `#/sigil/${encodeURIComponent(name)}`;

// owner and "you" stay neutral; the sharing chip (tone and label) comes from visibilityChip
function badges(sigil) {
  const { access } = sigil;
  if (!session.enabled || !access) return [];
  const chip = visibilityChip(access);
  const owner = access.owner_team ? `Team ${access.owner_team.name}` : access.owner ? `Owner: ${access.owner}` : 'No owner';
  return [
    h('span', { class: `chip ${chip.tone}`, title: owner }, chip.label),
    access.hidden && h('span', { class: 'chip chip-warn', title: 'Not listed for others' }, 'Hidden'),
    access.shared_by_link && h('span', { class: 'chip', title: 'Anyone with the link can view' }, 'Link'),
  ];
}

export const count = (n, noun) => `${n} ${noun}${n === 1 ? '' : 's'}`;

function dependencies(sigil) {
  if (!sigil.depends.length) return null;
  const shown = sigil.depends.slice(0, MAX_DEPENDENCIES_SHOWN);
  const more = sigil.depends.length - shown.length;
  return h('span', {}, 'Depends on ', shown.map((dep) => sigil.missing?.includes(dep)
    ? h('span', { class: 'chip chip-warn', }, `${dep} (missing)`)
    : h('a', { class: 'chip', href: href(dep) }, dep)), more > 0 && ` +${more}`);
}

/** One overflow menu per row; only what this viewer may do. Outside click / focus-out close it; Esc is handled by popups.js. */
function rowMenu(sigil, reload) {
  const close = () => { menu.open = false; };
  const act = (label, fn) => h('button', { type: 'button', class: 'menu-item', onclick: () => { close(); fn(); } }, label);
  const download = (label, hint, url, file) => h('a', { class: 'menu-item', href: url, download: file, onclick: close },
    h('span', {}, label), h('span', { class: 'muted' }, hint));
  const items = [
    !sigil.broken && session.can_create && act('Fork', () => forkSigil(sigil.name, sigil.collection)),
    !sigil.broken && download('Export archive', '.zip', api.exportUrl(sigil.name), `${sigil.name}.zip`),
    !sigil.broken && download('Export for web', 'main.py runner', api.exportWebUrl(sigil.name), `${sigil.name}-web.zip`),
    sigil.access?.manage && act('Settings', async () => (await settingsDialog(sigil.name, sigil.collection)) && reload()),
  ].filter(Boolean);
  if (!items.length) return null;
  const menu = h('details', { class: 'menu row-menu' },
    h('summary', { class: 'btn btn-quiet', 'aria-haspopup': 'menu', 'aria-label': `Actions for ${sigil.name}`, title: 'Actions' }, icon('more')),
    h('div', { class: 'menu-list menu-right' }, items));
  return h('div', { class: 'repo-actions' }, menu);
}

export function row(sigil, { reload, pickCollection }) {
  const { access } = sigil;
  const actions = rowMenu(sigil, reload);
  if (sigil.broken) {
    return h('li', { class: 'repo-row repo-broken' },
      h('div', { class: 'repo-main' }, h('div', { class: 'repo-title' }, h('strong', {}, sigil.name), h('span', { class: 'chip chip-warn' }, 'Unreadable')),
        h('p', { class: 'repo-desc' }, sigil.broken)), actions);
  }
  return h('li', { class: 'repo-row' },
    h('div', { class: 'repo-main' },
      h('div', { class: 'repo-title' }, h('a', { href: href(sigil.name) }, sigil.name),
        sigil.version && h('span', { class: 'muted' }, `v${sigil.version}`), badges(sigil)),
      sigil.description && h('p', { class: 'repo-desc' }, sigil.description),
      h('div', { class: 'repo-meta' },
        h('span', {}, `${count(sigil.commands, 'command')} · ${count(sigil.scripts, 'script')}`),
        sigil.collection && (pickCollection
          ? h('button', { type: 'button', class: 'tag', onclick: () => pickCollection(sigil.collection.id) }, sigil.collection.path)
          : h('span', { class: 'tag' }, sigil.collection.path)), // no list to filter here (team page): plain text, not a dead button
        sigil.open_issues > 0 && h('a', { class: 'muted issue-count', href: issueHref(sigil.name) },
          icon('issue-open', { size: 14 }), ` ${sigil.open_issues} open`),
        session.enabled && access?.owner && h('span', {}, access.owner_team && access.visibility === 'public'
          ? `${access.owner_team.name} · by ${access.owner}` : `by ${access.owner}`), // a private team sigil already shows its team in the chip
        dependencies(sigil))),
    actions);
}

/** Previous / next pager; `go(page)` does the navigation. Hidden when there is only one page. */
export function pager(page, pages, go) {
  return h('div', { class: 'pager', hidden: pages <= 1 },
    h('button', { type: 'button', disabled: page <= 1, onclick: () => go(page - 1) }, icon('chevron-left'), 'Previous'),
    h('span', { class: 'muted' }, `Page ${page} of ${pages}`),
    h('button', { type: 'button', disabled: page >= pages, onclick: () => go(page + 1) }, 'Next', icon('chevron-right')));
}

async function importFile(file, reload) {
  const buffer = await file.arrayBuffer();
  try {
    const imported = await api.importZip(buffer, false);
    toast(`Imported ${imported.name}`, 'success');
  } catch (error) {
    if (error.status !== 409) return toastError(error);
    const ok = await confirmDialog(`${error.message}. Replace it with the contents of ${file.name}?`,
      { title: 'Sigil exists', confirmLabel: 'Replace', danger: true });
    if (!ok) return;
    try { await api.importZip(buffer, true); toast('Replaced', 'success'); } catch (e) { return toastError(e); }
  }
  reload();
}

export async function mount(container) {
  // guests have no dashboard: the only thing they can do is search what was shared globally, and the search page says so
  if (session.enabled && !session.user) { location.replace('#/search'); return {}; }
  const state = { scope: session.enabled ? 'dashboard' : 'all', collection: '', cq: '', page: 1 };
  let ticket = 0;

  const list = h('ul', { class: 'repo-list' });
  const facets = h('nav', { class: 'facets', 'aria-label': 'Collections' });
  const pagerSlot = h('div');
  const count = h('p', { class: 'muted result-count', 'aria-live': 'polite' });
  const fileInput = h('input', { type: 'file', accept: '.zip', hidden: true,
    onchange: () => fileInput.files[0] && importFile(fileInput.files[0], load).finally(() => { fileInput.value = ''; }) });

  function change(patch) {
    Object.assign(state, { page: 1 }, patch);
    load();
  }

  /** value: '' (all), a collection id, or UNCOLLECTED. */
  const facet = (label, value, number, { selected = String(state.collection) === String(value), context = false } = {}) =>
    h('button', { type: 'button', class: context ? 'facet is-context' : 'facet', 'aria-current': selected ? 'true' : false,
      onclick: () => change({ collection: value }) }, h('span', {}, label), number !== undefined && h('span', { class: 'chip' }, number));

  /** Facets are not shown without accounts (no collections there), and always shown with them: "Manage collections" lives there. */
  function renderFacets(data) {
    facets.hidden = !session.enabled;
    setChildren(facets, h('h3', {}, 'Collections'), facet('All sigils', ''),
      collectionFilter({ query: state.cq, total: data.collections_total ?? data.collections.length, shown: data.collections.length,
        onSubmit: (cq) => change({ cq }) }),
      renderCollections(data.collections, { selectedId: state.collection,
        renderItem: (node, { selected }) => facet(node.name, node.id, node.subtree_count, { selected, context: node.context }) }),
      facet('No collection', UNCOLLECTED),
      h('button', { type: 'button', class: 'btn-quiet', onclick: async () => { await collectionsDialog(); load(); } },
        icon('folder'), 'Manage collections'));
  }

  function renderPager(data) {
    pagerSlot.replaceChildren(pager(state.page, data.pages, (page) => { state.page = page; load(); }));
  }

  const emptyState = () => {
    const filtering = state.collection || state.cq;
    return h('li', { class: 'empty' }, h('strong', {}, filtering ? 'No sigils match.' : 'No sigils yet.'));
  };

  async function load() {
    const mine = ++ticket;
    try {
      const data = await api.search({ scope: state.scope, collection: state.collection, cq: state.cq, page: state.page, per_page: PER_PAGE });
      if (mine !== ticket) return; // a newer search is already on its way
      state.page = Math.min(state.page, data.pages);
      renderFacets(data);
      renderPager(data);
      count.textContent = `${data.total} ${data.total === 1 ? 'sigil' : 'sigils'}`;
      const ctx = { reload: load, pickCollection: (id) => change({ collection: id }) };
      list.replaceChildren(...(data.items.length ? data.items.map((s) => row(s, ctx)) : [emptyState()]));
    } catch (e) { toastError(e); }
  }

  container.append(h('section', { class: 'page page-wide' },
    h('div', { class: 'page-head' },
      h('div', {}, h('h1', {}, 'Sigils')),
      h('div', { class: 'page-actions' },
        session.can_create && h('button', { type: 'button', onclick: () => fileInput.click() }, 'Import zip'),
        session.can_create && h('button', { type: 'button', class: 'btn-primary', onclick: () => createSigilFlow('', Number(state.collection) || null) }, icon('plus'), 'New sigil'),
        fileInput)),
    h('div', { class: 'repo-layout' }, facets,
      h('div', { class: 'repo-content' }, count, list, pagerSlot))));
  await load();
  return { unmount: () => { ticket += 1; } };
}
