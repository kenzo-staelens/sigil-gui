import { api } from '../api.js';
import { h } from '../dom.js';
import { cancelButton, dialogShell, open } from './dialog.js';
import { isTeamOwned } from './owner-field.js';
import { suggestInput } from './suggest-input.js';
import { toast, toastError } from './toast.js';

/** Teams the sigil may move to: ones you belong to with a role above viewer, other than its current team owner. */
async function targetTeams(owner) {
  return (await api.teams.mine()).filter((team) => team.my_role && team.my_role !== 'viewer' && !isTeamOwned(owner, team.id));
}

/**
 * One question: a team of yours, or "User…" with a username. `state` ({target, user}) keeps the answer across a refused
 * request, so the reopened dialog shows what was typed. Resolves to the request body ({owner_team} | {owner}) or null.
 */
async function askTarget(name, teams, state) {
  let body = null;
  const select = h('select', { id: 'move-target', onchange: () => show() },
    teams.map((t) => h('option', { value: t.id, selected: String(t.id) === state.target }, t.name)),
    h('option', { value: 'user', selected: state.target === 'user' }, 'User…'));
  const user = suggestInput({ id: 'move-user', label: 'Username', placeholder: 'Find user…', minChars: 1, value: state.user,
    lookup: (text) => api.users(text), onPick: () => show() });
  const userRow = h('div', { class: 'field' }, h('label', { for: 'move-user' }, 'Username'), user.element);
  const note = h('div', { class: 'help' });
  const error = h('div', { class: 'error', role: 'alert' });
  function show() {
    const team = teams.find((t) => String(t.id) === select.value);
    const who = user.input.value.trim();
    userRow.hidden = Boolean(team);
    note.textContent = team ? `Members of ${team.name} can edit it. You may lose access.` : who && `${who} becomes its owner.`;
  }
  user.input.addEventListener('input', show);
  show();

  const { dialog } = dialogShell({
    title: `Move ${name}`,
    body: h('div', { class: 'form' },
      h('div', { class: 'field' }, h('label', { for: 'move-target' }, 'New owner'), select),
      userRow, note, error),
    actions: [cancelButton(), h('button', { value: 'ok', class: 'btn-primary' }, 'Move')],
    formProps: { onsubmit: (event) => {
      Object.assign(state, { target: select.value, user: user.input.value.trim() });
      if (state.target === 'user' && !state.user) { event.preventDefault(); error.textContent = 'Required'; return; }
      body = state.target === 'user' ? { owner: state.user } : { owner_team: Number(state.target) };
    } },
  });
  return (await open(dialog)) === 'ok' ? body : null;
}

/**
 * Move a sigil to another owner. A refused request (unknown user, no team rights) shows its message and reopens the
 * dialog with the typed answer, until it works or the user cancels. Resolves to the server's answer
 * ({owner, created_by, collection_cleared}) or false.
 */
export async function moveOwnerDialog(name, owner) {
  let teams;
  try { teams = await targetTeams(owner); } catch (e) { toastError(e); return false; }
  const state = { target: teams[0] ? String(teams[0].id) : 'user', user: '' };
  for (;;) {
    const body = await askTarget(name, teams, state);
    if (!body) return false;
    try {
      const data = await api.sigils.setOwner(name, body);
      toast('Owner changed', 'success');
      return data;
    } catch (e) { toastError(e); }
  }
}
