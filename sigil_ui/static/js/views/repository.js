import { api } from '../api.js';
import { collectionsDialog } from '../components/collections-dialog.js';
import { collectionFilter, renderCollections } from '../components/collection-tree.js';
import { confirmDialog } from '../components/dialog.js';
import { pager } from '../components/find-form.js';
import { plural } from '../components/format.js';
import { icon } from '../components/icons.js';
import { PER_PAGE, UNCOLLECTED, row } from '../components/sigil-row.js';
import { toast, toastError } from '../components/toast.js';
import { h, setChildren } from '../dom.js';
import { session } from '../session.js';
import { createSigilFlow } from './create-sigil.js';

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
    const hadFocus = facets.contains(document.activeElement); // the rebuild drops focus; the selected facet takes it back
    facets.hidden = !session.enabled;
    setChildren(facets, h('h3', {}, 'Collections'), facet('All sigils', ''),
      collectionFilter({ query: state.cq, total: data.collections_total ?? data.collections.length, shown: data.collections.length,
        onSubmit: (cq) => change({ cq }) }),
      renderCollections(data.collections, { selectedId: state.collection,
        renderItem: (node, { selected }) => facet(node.name, node.id, node.subtree_count, { selected, context: node.context }) }),
      facet('No collection', UNCOLLECTED),
      h('button', { type: 'button', class: 'btn-quiet', onclick: async () => { await collectionsDialog(); load(); } },
        icon('folder'), 'Manage collections'));
    if (hadFocus) facets.querySelector('[aria-current="true"]')?.focus();
  }

  function renderPager(data) {
    setChildren(pagerSlot, pager(state.page, data.pages, (page) => { state.page = page; load(); }));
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
      count.textContent = plural(data.total, 'sigil');
      const ctx = { reload: load, pickCollection: (id) => change({ collection: id }) };
      setChildren(list, data.items.length ? data.items.map((s) => row(s, ctx)) : emptyState());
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
