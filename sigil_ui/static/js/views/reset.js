import { api } from '../api.js';
import { passwordProblem } from '../components/password-dialog.js';
import { toast, toastError } from '../components/toast.js';
import { h } from '../dom.js';
import { navigate } from '../router.js';
import { session } from '../session.js';

/** Set a password from an administrator's reset link (``#/reset?token=...``). Does not sign in. */
export async function mount(container, { query = {} } = {}) {
  if (!session.enabled) { navigate('#/'); return {}; }
  const token = query.token ?? '';
  const error = h('div', { class: 'banner banner-error', role: 'alert', hidden: Boolean(token) },
    'This link is incomplete. Open the full link your administrator sent you.');
  const next = h('input', { id: 'reset-pass', type: 'password', autocomplete: 'new-password', required: true, autofocus: true });
  const again = h('input', { id: 'reset-again', type: 'password', autocomplete: 'new-password', required: true });
  const submit = async (event) => {
    event.preventDefault();
    const problem = passwordProblem(next.value, again.value);
    if (problem) { error.textContent = problem; error.hidden = false; return; }
    try {
      await api.resetPassword(token, next.value);
      toast('Password set', 'success');
      navigate('#/login');
    } catch (e) {
      if (e.status >= 500 || e.status === 0) return toastError(e);
      error.textContent = e.message;
      error.hidden = false;
    }
  };
  container.append(h('section', { class: 'page auth-page' }, h('div', { class: 'auth-card' },
    h('h1', {}, 'Set a new password'),
    h('form', { class: 'form', onsubmit: submit },
      error,
      h('div', { class: 'field' }, h('label', { for: 'reset-pass' }, 'New password'), next),
      h('div', { class: 'field' }, h('label', { for: 'reset-again' }, 'Repeat the new password'), again),
      h('button', { type: 'submit', class: 'btn-primary', disabled: !token }, 'Set password')))));
  return {};
}
