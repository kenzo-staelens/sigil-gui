import { api } from '../api.js';
import { renderAccount } from '../components/account.js';
import { toastError } from '../components/toast.js';
import { h } from '../dom.js';
import { navigate } from '../router.js';
import { loadPreferences } from '../preferences.js';
import { loadSession, session } from '../session.js';

export async function mount(container) {
  const registering = location.hash.includes('register');
  if (!session.enabled) { navigate('#/'); return {}; }
  const error = h('div', { class: 'banner banner-error', role: 'alert', hidden: true });
  const user = h('input', { type: 'text', id: 'login-user', autocomplete: 'username', required: true, autofocus: true });
  const pass = h('input', { type: 'password', id: 'login-pass', autocomplete: registering ? 'new-password' : 'current-password', required: true, minLength: registering ? 8 : 0 });
  const submit = async (event) => {
    event.preventDefault();
    try {
      await (registering ? api.register(user.value, pass.value) : api.login(user.value, pass.value));
      await loadSession();
      await loadPreferences(); // applies the account's theme right after signing in
      renderAccount();
      navigate('#/');
    } catch (e) {
      if (e.status >= 500 || e.status === 0) return toastError(e);
      error.textContent = e.message;
      error.hidden = false;
    }
  };
  container.append(h('section', { class: 'page auth-page' }, h('div', { class: 'auth-card' },
    h('h1', {}, registering ? 'Create an account' : 'Sign in'),
    h('form', { class: 'form', onsubmit: submit },
      error,
      h('div', { class: 'field' }, h('label', { for: 'login-user' }, 'Username'), user),
      h('div', { class: 'field' }, h('label', { for: 'login-pass' }, 'Password'), pass),
      h('button', { type: 'submit', class: 'btn-primary' }, registering ? 'Create account' : 'Sign in')),
    h('p', { class: 'muted' },
      registering ? h('a', { href: '#/login' }, 'Sign in') : session.registration ? h('a', { href: '#/login/register' }, 'Create account') : 'Accounts are created by an administrator.'),
    !registering && h('p', { class: 'muted' }, 'Forgot your password? Ask an administrator for a reset link.'))));
  return {};
}
