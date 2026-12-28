import { api } from '../api.js';
import { avatar } from '../components/avatar.js';
import { confirmDialog, formDialog } from '../components/dialog.js';
import { findForm, pager } from '../components/find-form.js';
import { plural } from '../components/format.js';
import { attempt, membersPanel } from '../components/team-members.js';
import { collectionsPanel, sigilsPanel } from '../components/team-sigils.js';
import { toast, toastError } from '../components/toast.js';
import { icon } from '../components/icons.js';
import { h, setChildren } from '../dom.js';
import { navigate } from '../router.js';
import { session } from '../session.js';

const TEAMS_PER_PAGE = 20;
// Below this many teams the whole list fits on screen and a filter box is noise; a live query always keeps it visible.
const FILTER_FROM_TEAMS = 8;
const NAME_FIELD = { key: 'name', label: 'Team name', validate: (v) => (v.trim() ? '' : 'Required') };
const roleLabel = (team) => team.my_role ?? 'site admin';

// The router remounts the page on every #/teams/:id change; keeping the list query here stops a click from resetting it.
const listState = { q: '', page: 1 };

/** A team that still owns sigils answers 409 {sigils}: ask for the user who takes them over, then delete with transfer_to.
 * A refused name (unknown user) reopens the dialog with the name still typed, until it works or the user cancels. */
async function handOverAndDelete(team, sigils, afterDelete) {
  let user = '';
  for (;;) {
    const answer = await formDialog({ title: 'Hand over sigils', submitLabel: 'Hand over and delete',
      fields: [{ key: 'user', label: 'Username', value: user, validate: (v) => (v.trim() ? '' : 'Required'),
        hint: `"${team.name}" owns ${plural(sigils, 'sigil')}. Each moves to this user and keeps its visibility.` }] });
    if (!answer) return;
    user = answer.user;
    if (await attempt(() => api.teams.remove(team.id, user), 'Team deleted')) return afterDelete();
  }
}

function teamDetail(team, memberState, reload, afterDelete) {
  const rename = async () => {
    const answer = await formDialog({ title: 'Rename team', submitLabel: 'Rename', fields: [{ ...NAME_FIELD, value: team.name }] });
    if (answer && await attempt(() => api.teams.rename(team.id, answer.name), 'Team renamed')) reload();
  };
  const remove = async () => {
    if (!await confirmDialog(`Delete the team "${team.name}"? This cannot be undone.`, { confirmLabel: 'Delete', danger: true })) return;
    try {
      await api.teams.remove(team.id);
      toast('Team deleted', 'success');
      afterDelete();
    } catch (e) {
      if (e.status !== 409) return toastError(e);
      await handOverAndDelete(team, e.body?.sigils ?? 0, afterDelete);
    }
  };
  return h('div', { class: 'team-detail' },
    h('header', { class: 'detail-head' }, avatar(team.name, 56, true),
      h('div', { class: 'detail-title' }, h('h1', {}, team.name), h('p', { class: 'muted' }, `${plural(team.member_count, 'member')} · you are ${roleLabel(team)}`)),
      h('div', { class: 'page-actions' },
        team.is_owner && h('button', { type: 'button', onclick: rename }, 'Rename'),
        team.is_owner && h('button', { type: 'button', class: 'btn-danger', onclick: remove }, 'Delete team'))),
    sigilsPanel(team),
    collectionsPanel(team),
    membersPanel(team, memberState, reload));
}

export async function mount(container, params = {}) {
  if (!session.user) { navigate('#/login'); return {}; }
  const side = h('nav', { class: 'side-list', 'aria-label': 'Your teams' });
  const detail = h('div', { class: 'detail' });
  let ticket = 0;
  let memberState = { q: '', page: 1 };
  const listFind = findForm({ label: 'Find a team', placeholder: 'Filter…', value: listState.q, onFind: (q) => { Object.assign(listState, { q, page: 1 }); load(); } });

  const create = async () => {
    const answer = await formDialog({ title: 'New team', fields: [NAME_FIELD] });
    if (!answer) return;
    try {
      const team = await api.teams.create(answer.name);
      Object.assign(listState, { q: '', page: 1 });
      navigate(`#/teams/${team.id}`);
      toast('Team created', 'success');
    } catch (e) { toastError(e); }
  };
  const clearFilter = () => { listFind.input.value = ''; Object.assign(listState, { q: '', page: 1 }); load(); };

  const emptyDetail = (title) => h('div', { class: 'empty' }, h('strong', {}, title),
    h('button', { type: 'button', class: 'btn-primary', onclick: create }, 'New team'));

  function renderSide(data, selectedId) {
    const filtering = Boolean(listState.q);
    setChildren(side, h('div', { class: 'side-head' }, h('h2', {}, 'Teams'),
      h('button', { type: 'button', class: data.total || filtering ? 'btn-primary' : null, onclick: create }, icon('plus'), 'New')), // the empty state owns the primary action
    (data.total > FILTER_FROM_TEAMS || filtering) && listFind.element,
    filtering && h('p', { class: 'muted result-count', 'aria-live': 'polite' }, `${plural(data.total, 'team')} match “${listState.q}”`),
    data.items.map((t) => h('a', { class: 'side-item', href: `#/teams/${t.id}`, 'aria-current': String(t.id) === String(selectedId) ? 'page' : null },
      avatar(t.name, 28, true), h('span', { class: 'side-name', title: t.name }, t.name), h('span', { class: 'chip' }, roleLabel(t)))),
    filtering && !data.items.length && h('div', { class: 'empty empty-compact' }, h('strong', {}, 'No team matches.'),
      h('button', { type: 'button', onclick: clearFilter }, 'Clear filter')),
    pager(listState.page, data.pages, (page) => { listState.page = page; load(); }));
  }

  async function loadDetail(id, mine) {
    try {
      const team = await api.teams.get(id);
      if (mine !== ticket) return;
      const reload = () => loadDetail(id, ++ticket);
      setChildren(detail, teamDetail(team, memberState, reload, () => navigate('#/teams')));
    } catch (e) {
      if (mine !== ticket) return;
      setChildren(detail, h('div', { class: 'empty' }, h('strong', {}, 'This team is not available.'), h('span', {}, e.message)));
    }
  }

  async function load() {
    const mine = ++ticket;
    try {
      const data = await api.teams.search({ q: listState.q, page: listState.page, per_page: TEAMS_PER_PAGE });
      if (mine !== ticket) return;
      if (!data.items.length && listState.page > 1) { listState.page = Math.max(1, data.pages); return load(); }
      const selectedId = params.id ?? data.items[0]?.id;
      renderSide(data, selectedId);
      if (selectedId === undefined) {
        setChildren(detail, listState.q ? h('div', { class: 'empty' }, h('strong', {}, 'No team matches.'))
          : emptyDetail('You are not in any team yet.'));
        return;
      }
      await loadDetail(selectedId, mine);
    } catch (e) { toastError(e); }
  }

  container.append(h('section', { class: 'page page-wide split-page' }, side, detail));
  await load();
  return { unmount: () => { ticket += 1; } };
}
