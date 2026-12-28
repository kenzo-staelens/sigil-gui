import { api } from '../api.js';
import { h, setChildren } from '../dom.js';
import { session } from '../session.js';
import { collectionsDialog } from './collections-dialog.js';
import { renderCollections } from './collection-tree.js';
import { icon } from './icons.js';
import { pager } from './find-form.js';
import { plural } from './format.js';
import { isTeamOwned } from './owner-field.js';
import { toastError } from './toast.js';
import { PER_PAGE, row } from './sigil-row.js';
import { createSigilFlow } from './create-sigil-flow.js';

export const TEAM_SIGILS_PER_PAGE = PER_PAGE;

/**
 * The Sigils panel of a team: the team's sigils, server-paged (api.search with team=<id>), rows as on the sigil list.
 * Any member may create a sigil in the team, so "New sigil" shows only for members (viewers are read-only).
 */
export function sigilsPanel(team) {
  const state = { page: 1 };
  let ticket = 0;
  const list = h('ul', { class: 'repo-list' }, h('li', { class: 'repo-row muted' }, 'Loading…'));
  const pagerSlot = h('div');
  const count = h('p', { class: 'muted result-count', 'aria-live': 'polite', hidden: true });
  const canCreate = session.can_create && Boolean(team.my_role) && team.my_role !== 'viewer';
  const newSigil = () => createSigilFlow('', null, team.id);

  async function load() {
    const mine = ++ticket;
    try {
      const data = await api.search({ scope: 'all', team: team.id, page: state.page, per_page: TEAM_SIGILS_PER_PAGE });
      if (mine !== ticket) return; // a newer page is already in flight
      if (!data.items.length && state.page > 1) { state.page = Math.max(1, data.pages); return load(); }
      count.hidden = !data.total;
      count.textContent = plural(data.total, 'sigil');
      setChildren(list, data.items.length
        ? data.items.map((sigil) => row(sigil, { reload: load }))
        : h('li', { class: 'empty empty-compact' }, h('strong', {}, 'No sigils in this team yet.'),
          canCreate && h('span', {}, 'Any member can add one.'),
          canCreate && h('button', { type: 'button', class: 'btn-primary', onclick: newSigil }, icon('plus'), 'New sigil')));
      setChildren(pagerSlot, pager(state.page, data.pages, (page) => { state.page = page; load(); }));
    } catch (e) { toastError(e); }
  }
  load();
  return h('section', { class: 'panel' },
    h('div', { class: 'panel-head' }, h('h2', {}, 'Sigils'), canCreate && h('button', { type: 'button', onclick: newSigil }, icon('plus'), 'New sigil')),
    count, list, pagerSlot);
}

/**
 * The Collections panel of a team: its collection tree (read-only here) with counts. "Manage collections" (team owner
 * and admins only) opens the shared dialog; the dialog itself allows only what the viewer may do in the team.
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
  const canManage = team.my_role === 'owner' || team.my_role === 'admin';
  const manage = h('button', { type: 'button', class: 'btn-quiet', onclick: async () => { await collectionsDialog(); load(); } },
    icon('folder'), 'Manage collections');
  load();
  return h('section', { class: 'panel' }, h('div', { class: 'panel-head' }, h('h2', {}, 'Collections'), canManage && manage), tree);
}
