import { api } from '../api.js';
import { h, setChildren } from '../dom.js';
import { confirmDialog } from './dialog.js';
import { timeAgo } from './session-list.js';
import { toast, toastError } from './toast.js';
import { newTokenDialog } from './token-dialog.js';

const expiry = (t) => (t.expires_at ? (Date.parse(t.expires_at) < Date.now() ? `expired ${timeAgo(t.expires_at)}` : `expires ${timeAgo(t.expires_at)}`) : 'never expires');

/** Body of the "Access tokens" panel: explanation, list (or empty state), New token button. */
export function tokenList() {
  const list = h('ul', { class: 'member-list' }, h('li', { class: 'member-row muted' }, 'Loading tokens…'));
  const create = h('button', { type: 'button', class: 'btn-primary', onclick: async () => { if (await newTokenDialog()) await load(); } }, 'New token');
  const row = (t) => h('li', { class: 'member-row' }, h('div', { class: 'row-main' },
    h('div', { class: 'member-name' }, h('strong', {}, t.name), h('code', { class: 'muted' }, `${t.prefix}…`)),
    h('div', { class: 'muted row-meta' }, `${t.last_used ? `Last used ${timeAgo(t.last_used)}` : 'Never used'} · ${expiry(t)}`)),
  h('div', { class: 'row-actions' }, h('button', { type: 'button', class: 'btn-danger', 'aria-label': `Revoke token ${t.name}`, onclick: () => revoke(t) }, 'Revoke')));
  const empty = h('li', { class: 'empty empty-compact' }, h('strong', {}, 'No access tokens.'));

  async function load() {
    try {
      const tokens = await api.account.tokens();
      setChildren(list, tokens.length ? tokens.map(row) : empty);
    } catch (e) { setChildren(list, h('li', { class: 'member-row error', role: 'alert' }, e.message)); }
  }
  async function revoke(t) {
    if (!await confirmDialog(`Anything using “${t.name}” stops working right away.`, { title: 'Revoke token?', confirmLabel: 'Revoke', danger: true })) return;
    try { await api.account.revokeToken(t.id); toast('Token revoked', 'success'); await load(); } catch (e) { toastError(e); }
  }
  load();
  return h('div', {}, h('div', { class: 'panel-body session-head' },
    h('p', { class: 'muted' }, 'Read-only.'), create), list);
}
