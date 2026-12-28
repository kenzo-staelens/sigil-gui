import { h, setChildren } from '../dom.js';
import { open } from './dialog.js';

const MAX_RESULTS = 50;

const matches = (entry, words) => words.every((w) => entry.haystack.includes(w));

/**
 * Quick-find dialog. entries: [{label, detail?, badge?, ...anything}]; resolves to the chosen entry or null.
 * Type to filter (every word must match), arrows to move, Enter to pick, Esc to cancel.
 */
export async function pickFromPalette(entries, { placeholder = 'Search…' } = {}) {
  const indexed = entries.map((e) => ({ ...e, haystack: `${e.label} ${e.detail ?? ''} ${e.badge ?? ''}`.toLowerCase() }));
  let shown = [];
  let active = 0;
  let chosen = null;
  const list = h('ul', { class: 'palette-list', role: 'listbox', id: 'palette-list' });
  const input = h('input', {
    type: 'text', role: 'combobox', 'aria-controls': 'palette-list', 'aria-label': placeholder, placeholder, autocomplete: 'off',
    oninput: () => render(), onkeydown: (e) => key(e),
  });
  const dialog = h('dialog', { class: 'palette' }, h('form', { method: 'dialog' }, input, list));

  function render() {
    const words = input.value.toLowerCase().split(/\s+/).filter(Boolean);
    shown = indexed.filter((e) => matches(e, words)).slice(0, MAX_RESULTS);
    active = Math.min(active, Math.max(shown.length - 1, 0));
    setChildren(list, shown.length ? shown.map((entry, i) => h('li', {
      role: 'option', 'aria-selected': String(i === active),
      onmousedown: (e) => { e.preventDefault(); pick(entry); },
    }, h('span', { class: 'palette-label' }, entry.label), entry.badge && h('span', { class: 'chip' }, entry.badge),
    entry.detail && h('small', { class: 'muted' }, entry.detail)))
      : h('li', { class: 'muted palette-empty' }, 'Nothing found.'));
    list.children[active]?.scrollIntoView?.({ block: 'nearest' });
  }
  function pick(entry) { chosen = entry; dialog.close('ok'); }
  function key(e) {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      active = (active + (e.key === 'ArrowDown' ? 1 : -1) + shown.length) % Math.max(shown.length, 1);
      render();
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (shown[active]) pick(shown[active]);
    }
  }
  render();
  queueMicrotask(() => input.focus());
  await open(dialog);
  return chosen;
}
