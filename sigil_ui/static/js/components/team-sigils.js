import { api } from '../api.js';
import { h, setChildren } from '../dom.js';
import { session } from '../session.js';
import { collectionsDialog } from './collections-dialog.js';
import { renderCollections } from './collection-tree.js';
import { icon } from './icons.js';
import { pager, plural } from './find-form.js';
import { isTeamOwned } from './owner-field.js';
import { toastError } from './toast.js';
import { PER_PAGE, row } from '../views/repository.js';
import { createSigilFlow } from '../views/create-sigil.js';

export const TEAM_SIGILS_PER_PAGE = PER_PAGE;

/**
 * The Sigils panel of a team: the team's sigils, server-paged (api.search with team=<id>), rows as on the sigil list.
 * Any member may create a sigil in the team, so "New sigil" shows only for members.
 */
export function sigilsPanel(team) {
  const state = { page: 1 };
  let ticket = 0;
  const list = h('ul', { class: 'repo-list' });
  const pagerSlot = h('div');
  const count = h('p', { class: 'muted result-count', 'aria-live': 'polite' });
  const canCreate = session.can_create && Boolean(team.my_role);
  const newButton = h('button', { type: 'button', onclick: () => createSigilFlow('', null, team.id) }, icon('plus'), 'New sigil');

  async function load() {
    const mine = ++ticket;
    try {
      const data = await api.search({ scope: 'all', team: team.id, page: state.page, per_page: TEAM_SIGILS_PER_PAGE });
      if (mine !== ticket) return; // a newer page is already in flight
      if (!data.items.length && state.page > 1) { state.page = Math.max(1, data.pages); return load(); }
      newButton.className = data.total ? '' : 'btn-primary'; // the empty state owns the primary action
      count.textContent = plural(data.total, 'sigil');
      setChildren(list, data.items.length
        ? data.items.map((sigil) => row(sigil, { reload: load }))
        : h('li', { class: 'empty empty-compact' }, h('strong', {}, 'No sigils in this team yet.')));
      setChildren(pagerSlot, pager(state.page, data.pages, (page) => { state.page = page; load(); }));
    } catch (e) { toastError(e); }
  }
  load();
  return h('section', { class: 'panel' },
    h('div', { class: 'panel-head' }, h('h2', {}, 'Sigils'), canCreate && newButton),
    count, list, pagerSlot);
}

/**
 * The Collections panel of a team: its collection tree (read-only here) with counts. "Manage collections" opens the
 * shared dialog; the dialog itself allows only what the viewer may do in the team.
 */
export function collectionsPanel(team) {
  const tree = h('div', { class: 'panel-body' });
  async function load() {
    try {
      const { items } = await api.collections.list({ limit: 200 });
      const own = items.filter((c) => isTeamOwned(c.owner, team.id));
      setChildren(tree, own.length
        ? renderCollections(own, { renderItem: (node) => h('span', { class: 'facet' }, h('span', {}, node.name), h('span', { class: 'chip' }, node.subtree_count)) })
        : h('p', { class: 'muted' }, 'No collections in this team yet.'));
    } catch (e) { toastError(e); }
  }
  const manage = h('button', { type: 'button', class: 'btn-quiet', onclick: async () => { await collectionsDialog(); load(); } },
    icon('folder'), 'Manage collections');
  load();
  return h('section', { class: 'panel' }, h('div', { class: 'panel-head' }, h('h2', {}, 'Collections'), manage), tree);
}
