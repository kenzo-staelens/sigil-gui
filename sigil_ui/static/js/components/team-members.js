import { api } from '../api.js';
import { h, setChildren } from '../dom.js';
import { session } from '../session.js';
import { avatar } from './avatar.js';
import { confirmDialog } from './dialog.js';
import { findForm, pager } from './find-form.js';
import { plural } from './format.js';
import { suggestInput } from './suggest-input.js';
import { toast, toastError } from './toast.js';

export const MEMBERS_PER_PAGE = 25;
// A member filter only earns its space once the list no longer fits one glance; a short team shows everyone.
export const MEMBER_FILTER_FROM = 8;

export const attempt = async (action, message) => {
  try { await action(); if (message) toast(message, 'success'); return true; } catch (e) { toastError(e); return false; }
};

const ROLE_LABELS = { member: 'Member', viewer: 'Viewer', admin: 'Admin' };
/** Roles the viewer may grant: only the owner grants Admin. */
const grantable = (team) => (team.is_owner ? ['member', 'viewer', 'admin'] : ['member', 'viewer']);
const roleOptions = (team, selected) => grantable(team).map((r) => h('option', { value: r, selected: r === selected }, ROLE_LABELS[r]));

function memberRow(team, member, reload) {
  const isOwner = member.role === 'owner';
  const self = member.name === session.user;
  const role = isOwner || !team.is_owner
    ? h('span', { class: 'chip' }, member.role)
    : h('select', { 'aria-label': `Role of ${member.name}`,
      onchange: () => attempt(() => api.teams.setRole(team.id, member.name, role.value), 'Role updated').then(reload) },
    roleOptions(team, member.role));
  const removable = !isOwner && (self || team.is_owner || (team.can_manage && ['member', 'viewer'].includes(member.role)));
  const remove = async () => {
    const message = self ? `Leave the team "${team.name}"?` : `Remove ${member.name} from "${team.name}"?`;
    if (await confirmDialog(message, { confirmLabel: self ? 'Leave' : 'Remove', danger: true }) &&
        await attempt(() => api.teams.removeMember(team.id, member.name), self ? 'You left the team' : 'Member removed')) reload();
  };
  const transfer = async () => {
    if (await confirmDialog(`Make ${member.name} the owner of "${team.name}"? You stay on as team admin.`, { confirmLabel: 'Transfer' }) &&
        await attempt(() => api.teams.transfer(team.id, member.name), 'Ownership transferred')) reload();
  };
  return h('li', { class: 'member-row' },
    avatar(member.name, 32),
    h('div', { class: 'member-name' }, h('strong', {}, member.name), self && h('span', { class: 'chip' }, 'you')),
    role,
    h('div', { class: 'row-actions' },
      team.is_owner && !isOwner && h('button', { type: 'button', onclick: transfer }, 'Make owner'),
      removable && h('button', { type: 'button', class: 'btn-danger', onclick: remove }, self ? 'Leave' : 'Remove')));
}

/**
 * "Add a member": search the accounts as you type, pick one, choose a role. `loaded` holds the names on the page
 * currently shown, only to trim the suggestions; duplicates are rejected by the server and its message is shown.
 */
function addMemberForm(team, loaded, reload) {
  const picker = suggestInput({ id: 'add-member', label: 'Find a user', placeholder: 'Find user…', minChars: 1,
    lookup: async (text) => (await api.users(text)).filter((n) => !loaded.has(n)) });
  const role = h('select', { 'aria-label': 'Role' }, roleOptions(team, 'member'));
  return h('form', { class: 'add-member', onsubmit: async (e) => {
    e.preventDefault();
    const name = picker.input.value.trim();
    if (name && await attempt(() => api.teams.addMember(team.id, name, role.value), `${name} added`)) reload();
  } }, picker.element, role, h('button', { type: 'submit', class: 'btn-primary' }, 'Add member'));
}

/**
 * The Members panel: server-paged (MEMBERS_PER_PAGE) with its own filter. `state` ({q, page}) belongs to the caller so
 * the filter survives the re-render after a mutation. `reload` re-fetches the whole team (header count included).
 */
export function membersPanel(team, state, reload) {
  const loaded = new Set();
  const list = h('ul', { class: 'member-list' });
  const summary = h('p', { class: 'muted result-count panel-note', 'aria-live': 'polite' });
  const pagerSlot = h('div');
  const find = findForm({ label: 'Find a member', placeholder: 'Filter…', value: state.q,
    onFind: (q) => { Object.assign(state, { q, page: 1 }); load(); } });
  const filterable = team.member_count > MEMBER_FILTER_FROM || Boolean(state.q);
  let ticket = 0;

  async function load() {
    const mine = ++ticket;
    try {
      const data = await api.teams.members(team.id, { q: state.q, page: state.page, per_page: MEMBERS_PER_PAGE });
      if (mine !== ticket) return; // a newer request is already in flight
      if (!data.items.length && state.page > 1) { state.page = Math.max(1, data.pages); return load(); } // last row of the last page was removed
      loaded.clear();
      data.items.forEach((m) => loaded.add(m.name));
      summary.textContent = state.q ? `${plural(data.total, 'member')} match “${state.q}”` : '';
      summary.hidden = !state.q;
      setChildren(list, data.items.length ? data.items.map((m) => memberRow(team, m, reload))
        : h('li', { class: 'empty empty-compact' }, h('strong', {}, 'No member matches.'),
          h('button', { type: 'button', onclick: () => { find.input.value = ''; Object.assign(state, { q: '', page: 1 }); load(); } }, 'Clear filter')));
      setChildren(pagerSlot, pager(state.page, data.pages, (page) => { state.page = page; load(); }));
    } catch (e) { toastError(e); }
  }
  load();
  return h('section', { class: 'panel' },
    h('div', { class: 'panel-head' }, h('h2', {}, 'Members'), filterable && find.element),
    team.can_manage && h('div', { class: 'panel-body' }, addMemberForm(team, loaded, reload)),
    summary, list, pagerSlot);
}
