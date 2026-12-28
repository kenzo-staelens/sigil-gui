import { api } from '../api.js';
import { h } from '../dom.js';
import { cancelButton, dialogShell, open } from './dialog.js';

/** Asks for the password (the server re-checks it) and deletes the account. Stays open with the reason when refused. Resolves true once deleted. */
export async function deleteAccountDialog() {
  const password = h('input', { id: 'delete-password', type: 'password', autocomplete: 'current-password', required: true });
  const error = h('div', { class: 'error', role: 'alert' });
  const submit = h('button', { type: 'submit', value: 'ok', class: 'btn-danger' }, 'Delete account');
  const { dialog } = dialogShell({
    title: 'Delete account',
    body: [
      h('p', { class: 'muted' }, 'Your personal sigils stay, visible to admins only. Team sigils stay with their team. Teams you own must be transferred first.'),
      h('div', { class: 'field' }, h('label', { for: 'delete-password' }, 'Password'), password),
      error,
    ],
    actions: [cancelButton(), submit],
    formProps: { onsubmit: async (event) => {
      event.preventDefault(); // stay open until the server has answered
      submit.disabled = true;
      try {
        await api.account.delete(password.value);
        dialog.close('ok');
      } catch (e) {
        error.textContent = e.message;
        submit.disabled = false;
      }
    } },
  });
  queueMicrotask(() => password.focus());
  return (await open(dialog)) === 'ok';
}
