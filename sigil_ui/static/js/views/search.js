import { api } from '../api.js';
import { avatar } from '../components/avatar.js';
import { pager } from '../components/find-form.js';
import { plural } from '../components/format.js';
import { collectionFilter, renderCollections } from '../components/collection-tree.js';
import { PER_PAGE, UNCOLLECTED, row } from '../components/sigil-row.js';
import { toastError } from '../components/toast.js';
import { h, setChildren } from '../dom.js';
import { navigate } from '../router.js';
import { session } from '../session.js';

/* EXTENSION POINT: result types. The "Type" group in the rail is built from this list.
   To add Teams: push { id: 'teams', label: 'Teams', run, render } where
     run({ q, scope, collection, page }, size = PER_PAGE) -> Promise<{ items, total, pages, collections }>   (collections may be [])
     available() -> bool (optional: hide the type from the rail), prompt() -> node shown while q is empty (optional)
     render(item, ctx) -> <li> ; ctx = { reload, pickCollection }
   and, if the type has no scopes/collections, set `scoped: false` so those rail groups are hidden for it. */
const RESULT_TYPES = [
  { id: 'sigils', label: 'Sigils', noun: 'sigil', nouns: 'sigils', scoped: true,
    run: (state, size = PER_PAGE) => api.search({ ...state, per_page: size }),
    render: (item, ctx) => row(item, ctx) },
  { id: 'teams', label: 'Teams', noun: 'team', nouns: 'teams', scoped: false,
    available: () => session.enabled && !!session.user,
    run: async ({ q, page }, size = PER_PAGE) => ({ ...(await api.teams.search({ q, page, per_page: size })), collections: [] }),
    prompt: teamsPrompt,
    render: teamRow },
];

const availableTypes = () => RESULT_TYPES.filter((t) => t.available?.() ?? true);

function teamRow(team) {
  return h('li', { class: 'repo-row team-result' }, avatar(team.name, 36, true),
    h('div', { class: 'repo-main' },
      h('div', { class: 'repo-title' }, h('a', { href: `#/teams/${team.id}` }, team.name), h('span', { class: 'chip' }, team.my_role ?? 'site admin')),
      h('div', { class: 'repo-meta' }, h('span', {}, plural(team.member_count, 'member')))));
}

function teamsPrompt() {
  return h('div', { class: 'empty' },
    h('strong', {}, 'Search teams'),
    h('span', {}, 'Only teams you belong to are searched.'));
}

const SCOPES = [['all', 'Everywhere'], ['mine', 'Yours'], ['shared', 'Shared with you'], ['explore', 'Global']];

/** Scopes this visitor may use: guests only see global sigils, single-user mode has just "all". */
function allowedScopes() {
  if (!session.enabled) return [];
  return session.user ? SCOPES : SCOPES.filter(([id]) => id === 'explore');
}

const defaultScope = () => (!session.enabled ? 'all' : session.user ? 'all' : 'explore');

function readState(query) {
  const scopes = allowedScopes().map(([id]) => id);
  const scope = scopes.includes(query.scope) ? query.scope : defaultScope();
  const type = availableTypes().find((t) => t.id === query.type) ?? RESULT_TYPES[0];
  return { type, q: (query.q ?? '').trim(), scope, collection: query.collection ?? '', cq: (query.cq ?? '').trim(),
    page: Math.max(1, parseInt(query.page, 10) || 1) };
}

/** The URL for a state with some fields changed; defaults are left out so links stay short. */
function hashFor(state, patch = {}) {
  const next = { ...state, page: 1, ...patch };
  const params = new URLSearchParams();
  if (next.q) params.set('q', next.q);
  if (next.type !== RESULT_TYPES[0]) params.set('type', next.type.id);
  if (next.scope !== defaultScope()) params.set('scope', next.scope);
  if (next.collection) params.set('collection', next.collection);
  if (next.cq) params.set('cq', next.cq);
  if (next.page > 1) params.set('page', next.page);
  const text = params.toString();
  return text ? `#/search?${text}` : '#/search';
}

const railLink = (label, href, active, number, context = false) => h('a', { class: context ? 'facet is-context' : 'facet', href, 'aria-current': active ? 'true' : false },
  h('span', {}, label), number !== undefined && h('span', { class: 'chip' }, number));
const group = (title, ...links) => h('nav', { class: 'facets', 'aria-label': title }, h('h3', {}, title), ...links);

function rail(state, data, totals) {
  const scopes = allowedScopes();
  const { collections } = data;
  const showCollections = state.type.scoped && (collections.length > 0 || state.collection);
  return h('div', { class: 'search-rail' },
    group('Type', availableTypes().map((t) => railLink(t.label, hashFor(state, { type: t, scope: defaultScope(), collection: '' }), t === state.type, totals.get(t)))),
    state.type.scoped && scopes.length > 1 && group('Scope', scopes.map(([id, label]) => railLink(label, hashFor(state, { scope: id, collection: '' }), id === state.scope))),
    showCollections && group('Collections',
      collectionFilter({ query: state.cq, total: data.collections_total ?? collections.length, shown: collections.length,
        onSubmit: (cq) => navigate(hashFor(state, { cq })) }),
      railLink('All collections', hashFor(state, { collection: '' }), !state.collection),
      renderCollections(collections, { selectedId: state.collection,
        renderItem: (node, { selected }) => railLink(node.name, hashFor(state, { collection: node.id }), selected, node.subtree_count, node.context) }),
      railLink('No collection', hashFor(state, { collection: UNCOLLECTED }), state.collection === UNCOLLECTED)));
}

function sigilsPrompt() {
  return h('div', { class: 'empty' },
    h('strong', {}, 'Search sigils'),
    session.enabled && !session.user && h('span', {}, 'Without an account you search sigils that were shared globally.'));
}

function noResults(state) {
  if (!state.type.scoped) {
    return h('li', { class: 'empty' },
      h('strong', {}, `No ${state.type.nouns} match “${state.q}”.`),
      h('a', { class: 'btn', href: hashFor(state, { type: RESULT_TYPES[0] }) }, `Search sigils for “${state.q}”`));
  }
  const filtered = state.collection || state.cq || state.scope !== defaultScope();
  return h('li', { class: 'empty' },
    h('strong', {}, `No ${state.type.nouns} match “${state.q}”.`),
    filtered && h('a', { class: 'btn', href: hashFor(state, { scope: defaultScope(), collection: '', cq: '' }) }, 'Clear filters'));
}

/** Result count per type for the rail. One size-1 request per other type; a failed one just shows no number. */
async function totalsFor(state, activeTotal) {
  const entries = await Promise.all(availableTypes().map(async (t) => {
    if (t === state.type) return [t, activeTotal];
    try { return [t, (await t.run({ q: state.q, scope: defaultScope(), collection: '', page: 1 }, 1)).total]; } catch { return [t, undefined]; }
  }));
  return new Map(entries);
}

export async function mount(container, params) {
  const state = readState(params.query ?? {});
  let ticket = 0;
  const lede = h('p', { class: 'lede', 'aria-live': 'polite' }, state.q ? 'Searching…' : '');
  const body = h('div', { class: 'repo-content' });
  const layout = h('div', { class: 'repo-layout' }, body);
  const ctx = { reload: () => load(), pickCollection: (id) => navigate(hashFor(state, { collection: id })) };

  async function load() {
    const mine = ++ticket;
    if (!state.q) { // searching is explicit: no query, no list (design doc 5.3)
      layout.classList.add('no-rail');
      return setChildren(body, (state.type.prompt ?? sigilsPrompt)());
    }
    try {
      const data = await state.type.run({ scope: state.scope, q: state.q, collection: state.collection, cq: state.cq, page: state.page });
      if (mine !== ticket) return;
      const page = Math.min(state.page, data.pages);
      lede.textContent = `${plural(data.total, 'result')} for “${state.q}”`;
      const totals = await totalsFor(state, data.total);
      if (mine !== ticket) return;
      layout.classList.remove('no-rail');
      setChildren(layout, rail(state, data, totals), body);
      setChildren(body, h('ul', { class: 'repo-list' }, data.items.length ? data.items.map((item) => state.type.render(item, ctx)) : noResults(state)),
        pager(page, data.pages, (to) => navigate(hashFor(state, { page: to }))));
    } catch (e) { lede.textContent = ''; toastError(e); }
  }

  container.append(h('section', { class: 'page page-wide' },
    h('div', { class: 'page-head' }, h('div', {}, h('h1', {}, 'Search'), lede)),
    session.enabled && !session.user && h('div', { class: 'banner' }, 'Guest: ', h('a', { href: '#/login' }, 'sign in'), ' to search your sigils and teams.'),
    layout));
  await load();
  return { unmount: () => { ticket += 1; } };
}
