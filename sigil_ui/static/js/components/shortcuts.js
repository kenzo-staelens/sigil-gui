import { h } from '../dom.js';
import { session } from '../session.js';
import { navigate } from '../router.js';
import { open, cancelButton } from './dialog.js';

const TYPING = 'input, textarea, select, [contenteditable]';
const CHORD_MS = 1000; // the second key of "g then s/t/i" must follow within this time

/**
 * The one table of shortcuts, listed by "?". key: one key ('/') or a chord ('g s'). run: the action, null for
 * keys another view handles (the sigil editor's Ctrl+ keys, listed here as text only). when(): shown and active.
 * Mirrors the navbar: Sigils hidden for guests, Teams only signed in with accounts on, Issues only with session.issues.
 */
const SHORTCUTS = [
  { key: '/', label: 'Search sigils and teams', when: () => true,
    run: () => { const input = document.getElementById('nav-search-input'); input.focus(); input.select(); } },
  { key: '?', label: 'Show this list', when: () => true, run: showHelp },
  { key: 'g s', label: 'Go to Sigils', when: () => !(session.enabled && !session.user), run: () => navigate('#/') },
  { key: 'g t', label: 'Go to Teams', when: () => session.enabled && Boolean(session.user), run: () => navigate('#/teams') },
  { key: 'g i', label: 'Go to Issues', when: () => Boolean(session.issues), run: () => navigate('#/issues') },
  { key: 'Ctrl+S', label: 'Save (sigil editor)', when: () => true, run: null },
  { key: 'Ctrl+K', label: 'Jump to a command, argument or file (sigil editor)', when: () => true, run: null },
  { key: 'Ctrl+Z', label: 'Undo (sigil editor)', when: () => true, run: null },
  { key: 'Ctrl+Y', label: 'Redo (sigil editor)', when: () => true, run: null },
];

/** A plain dialog listing every shortcut that is active now. */
function showHelp() {
  const dialog = h('dialog', { 'aria-labelledby': 'shortcuts-title' },
    h('form', { method: 'dialog' },
      h('h2', { id: 'shortcuts-title' }, 'Keyboard shortcuts'),
      h('dl', { class: 'shortcut-list' }, SHORTCUTS.filter((s) => s.when()).map((s) => [
        h('dt', {}, s.key.split(' ').map((k) => h('kbd', {}, k))),
        h('dd', {}, s.label),
      ])),
      h('div', { class: 'dialog-actions' }, cancelButton('Close'))));
  open(dialog);
}

let prefix = ''; // "g" while a chord's second key may still come
let prefixTimer = 0;

function onKeydown(event) {
  if (event.ctrlKey || event.metaKey || event.altKey || event.isComposing) return;
  if (event.target.closest?.(TYPING) || document.querySelector('dialog[open]')) return;
  clearTimeout(prefixTimer);
  const find = (key) => SHORTCUTS.find((s) => s.key === key && s.run && s.when());
  const row = (prefix && find(`${prefix} ${event.key}`)) || find(event.key);
  prefix = '';
  if (row) {
    event.preventDefault();
    row.run();
  } else if (SHORTCUTS.some((s) => s.run && s.key.startsWith(`${event.key} `))) {
    prefix = event.key;
    prefixTimer = setTimeout(() => { prefix = ''; }, CHORD_MS);
  }
}

/** One document listener for every single key and chord in SHORTCUTS. */
export function initShortcuts() {
  document.addEventListener('keydown', onKeydown);
}
