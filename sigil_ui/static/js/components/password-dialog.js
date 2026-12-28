import { api } from '../api.js';
import { toast } from './toast.js';
import { open } from './dialog.js';
import { h } from '../dom.js';

export const MIN_PASSWORD = 8;

const passwordField = (id, label, autocomplete, hint) => {
  const input = h('input', { id, type: 'password', autocomplete, required: true });
  return { input, row: h('div', { class: 'field' }, h('label', { for: id }, label), input, hint && h('div', { class: 'help' }, hint)) };
};

/** First problem with the new password, or '' when it is fine. */
export const passwordProblem = (next, again) => next.length < MIN_PASSWORD ? `Use at least ${MIN_PASSWORD} characters.`
  : next !== again ? 'The two new passwords differ.' : '';

/**
 * Change your own password. The dialog stays open (with the reason) while the server refuses,
 * e.g. a wrong current password, so nothing typed is lost. Resolves true once changed.
 */
export async function changePasswordDialog() {
  const current = passwordField('pw-current', 'Current password', 'current-password');
  const next = passwordField('pw-new', 'New password', 'new-password', `At least ${MIN_PASSWORD} characters.`);
  const again = passwordField('pw-again', 'Repeat the new password', 'new-password');
  const error = h('div', { class: 'error', role: 'alert' });
  const submit = h('button', { type: 'submit', value: 'ok', class: 'btn-primary' }, 'Change password');
  const dialog = h('dialog', { 'aria-labelledby': 'pw-title' }, h('form', { method: 'dialog', onsubmit: async (event) => {
    event.preventDefault(); // stay open until the server has answered
    if (event.submitter?.value === 'cancel') return dialog.close('cancel');
    error.textContent = passwordProblem(next.input.value, again.input.value);
    if (error.textContent) return;
    submit.disabled = true;
    try {
      await api.changePassword(current.input.value, next.input.value);
      toast('Password changed', 'success');
      dialog.close('ok');
    } catch (e) {
      error.textContent = e.message;
      submit.disabled = false;
    }
  } },
  h('h2', { id: 'pw-title' }, 'Change password'),
  h('p', { class: 'muted' }, 'Other sessions are signed out.'), current.row, next.row, again.row, error,
  h('div', { class: 'dialog-actions' }, h('button', { type: 'button', value: 'cancel', onclick: () => dialog.close('cancel') }, 'Cancel'), submit)));
  queueMicrotask(() => current.input.focus());
  return (await open(dialog)) === 'ok';
}
