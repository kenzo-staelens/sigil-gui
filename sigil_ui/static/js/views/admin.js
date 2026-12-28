import { api } from '../api.js';
import { confirmDialog, formDialog } from '../components/dialog.js';
import { icon } from '../components/icons.js';
import { resetLinkDialog } from '../components/reset-link-dialog.js';
import { toast, toastError } from '../components/toast.js';
import { h, setChildren } from '../dom.js';
import { navigate } from '../router.js';
import { isAdmin, session } from '../session.js';

const attempt = async (action, message) => {
  try { await action(); if (message) toast(message, 'success'); return true; } catch (e) { toastError(e); return false; }
};

async function addUser(reload) {
  const answer = await formDialog({
    title: 'New account', submitLabel: 'Create',
    fields: [
      { key: 'name', label: 'Username', validate: (v) => (/^[A-Za-z0-9][A-Za-z0-9_.@-]{0,63}$/.test(v) ? '' : 'Letters, digits, _ - . @') },
      { key: 'password', label: 'Initial password', secret: true, hint: 'Min 8 characters.', validate: (v) => (v.length >= 8 ? '' : 'At least 8 characters') },
      { key: 'role', label: 'Role', type: 'select', value: 'user', options: [{ value: 'user', label: 'User' }, { value: 'admin', label: 'Site administrator' }] },
    ],
  });
  if (answer && await attempt(() => api.admin.createUser(answer), `Created ${answer.name}`)) reload();
}

function userRow(user, reload) {
  const self = user.name === session.user;
  const role = h('select', { 'aria-label': `Role of ${user.name}`, disabled: self,
    onchange: () => attempt(() => api.admin.updateUser(user.name, { role: role.value }), 'Role updated').then(reload) },
  ['user', 'admin'].map((r) => h('option', { value: r, selected: r === user.role }, r)));
  const disabled = h('input', { type: 'checkbox', checked: user.disabled, disabled: self, 'aria-label': `Disable ${user.name}`,
    onchange: () => attempt(() => api.admin.updateUser(user.name, { disabled: disabled.checked }), disabled.checked ? 'Account disabled' : 'Account enabled').then(reload) });
  const resetPassword = async () => {
    const answer = await formDialog({ title: `New password for ${user.name}`, submitLabel: 'Set',
      fields: [{ key: 'password', label: 'Password', secret: true, validate: (v) => (v.length >= 8 ? '' : 'At least 8 characters') }] });
    if (answer) attempt(() => api.admin.updateUser(user.name, { password: answer.password }), 'Password set (they are signed out)');
  };
  const resetLink = async () => {
    try { await resetLinkDialog(user.name, await api.admin.issueReset(user.name)); } catch (e) { toastError(e); }
  };
  const remove = async () => {
    if (await confirmDialog(`Delete the account "${user.name}"? Their sigils stay, owned by nobody (admins only). Teams they own must be transferred first.`, { confirmLabel: 'Delete', danger: true })) {
      if (await attempt(() => api.admin.deleteUser(user.name), 'Account deleted')) reload();
    }
  };
  return h('tr', {}, h('td', { class: 'mono' }, user.name, self && h('span', { class: 'chip' }, 'you')), h('td', {}, role),
    h('td', {}, disabled), h('td', {}, h('div', { class: 'row-actions' }, h('button', { type: 'button', onclick: resetPassword }, 'Set password'),
      !self && h('button', { type: 'button', onclick: resetLink }, 'Reset link'),
      !self && h('button', { type: 'button', class: 'btn-danger', onclick: remove }, 'Delete'))));
}

export async function mount(container) {
  if (!isAdmin()) { navigate('#/'); return {}; }
  const users = h('tbody');
  async function load() {
    try { setChildren(users, (await api.admin.users()).map((user) => userRow(user, load))); } catch (e) { toastError(e); }
  }
  container.append(h('section', { class: 'page' },
    h('div', { class: 'page-head' }, h('div', {}, h('h1', {}, 'Site administration'))),
    h('div', { class: 'page-head' }, h('h2', {}, 'Accounts'), h('div', { class: 'page-actions' }, h('button', { type: 'button', class: 'btn-primary', onclick: () => addUser(load) }, icon('plus'), 'New account'))),
    h('table', { class: 'table' }, h('thead', {}, h('tr', {}, ['Username', 'Role', 'Disabled', ''].map((t) => h('th', {}, t)))), users)));
  await load();
  return {};
}
