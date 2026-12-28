import { api } from '../api.js';
import { h } from '../dom.js';
import { session } from '../session.js';
import { cancelButton, open } from './dialog.js';
import { toast } from './toast.js';

const EXPIRY = [['30', '30 days'], ['90', '90 days'], ['365', '365 days'], ['', 'No expiry']];
export const curlExample = (user, token) => `curl -u ${user}:${token} ${location.origin}/registry/index.json`;

/** Step 2: the secret, shown once. Resolves when the user confirms they copied it. */
function secretStep(created) {
  const example = curlExample(session.user, created.token);
  const copy = (text, what) => navigator.clipboard?.writeText(text).then(() => toast(`${what} copied`, 'success'), () => toast('Copy failed: select the text and copy it by hand', 'error'));
  const field = h('input', { id: 'token-secret', type: 'text', readOnly: true, class: 'mono', value: created.token, onfocus: (e) => e.target.select() });
  const dialog = h('dialog', { 'aria-labelledby': 'tok-title' }, h('form', { method: 'dialog' },
    h('h2', { id: 'tok-title' }, 'Token created'),
    h('p', { class: 'muted' }, 'Copy it now; it is not shown again.'),
    h('div', { class: 'field' }, h('label', { for: 'token-secret' }, created.name),
      h('div', { class: 'list-row' }, field, h('button', { type: 'button', onclick: () => copy(created.token, 'Token') }, 'Copy'))),
    h('div', { class: 'field' }, h('div', { class: 'label' }, 'Try it'),
      h('pre', { class: 'token-example' }, h('code', {}, example)),
      h('div', { class: 'help' }, 'Use as the HTTP Basic password. Read only.'),
      h('div', {}, h('button', { type: 'button', onclick: () => copy(example, 'Example') }, 'Copy example'))),
    h('div', { class: 'dialog-actions' }, h('button', { value: 'ok', class: 'btn-primary', autofocus: true }, 'I have copied it'))));
  return open(dialog); // Esc closes it like any dialog: the secret is then gone (revoke and create a new token)
}

/** Ask for a name and expiry, create the token, show the secret once. Resolves true when a token was created. */
export async function newTokenDialog() {
  const name = h('input', { id: 'token-name', type: 'text', maxLength: 60, autocomplete: 'off', required: true, placeholder: 'e.g. CI server' });
  const expiry = h('select', { id: 'token-expiry' }, EXPIRY.map(([value, label]) => h('option', { value, selected: value === '90' }, label)));
  const error = h('div', { class: 'error', role: 'alert' });
  const submit = h('button', { type: 'submit', value: 'ok', class: 'btn-primary' }, 'Create token');
  let created = null;
  const dialog = h('dialog', { 'aria-labelledby': 'newtok-title' }, h('form', { method: 'dialog', onsubmit: async (event) => {
    event.preventDefault(); // stay open until the server has answered
    if (event.submitter?.value === 'cancel') return dialog.close('cancel');
    if (!name.value.trim()) { error.textContent = 'Give the token a name so you can recognise it later.'; return; }
    submit.disabled = true;
    try {
      created = await api.account.createToken(name.value.trim(), Number(expiry.value));
      dialog.close('ok');
    } catch (e) { error.textContent = e.message; submit.disabled = false; }
  } },
  h('h2', { id: 'newtok-title' }, 'New access token'),
  h('div', { class: 'field' }, h('label', { for: 'token-name' }, 'Name'), name),
  h('div', { class: 'field' }, h('label', { for: 'token-expiry' }, 'Expires'), expiry),
  error, h('div', { class: 'dialog-actions' }, cancelButton(), submit)));
  queueMicrotask(() => name.focus());
  if ((await open(dialog)) !== 'ok' || !created) return false;
  await secretStep(created);
  return true;
}
