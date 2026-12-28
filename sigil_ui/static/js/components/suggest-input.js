import { h, setChildren, uid } from '../dom.js';

const DEBOUNCE_MS = 150;

/**
 * Text input with a dropdown of suggestions. ``lookup(text)`` returns (or resolves to) the strings to offer; it may be async
 * (users are searched on the server). Picking one fills the input and calls ``onPick``.
 * Own dropdown instead of <datalist>, same reason as widgets/combo.js.
 */
export function suggestInput({ lookup, id, value = '', placeholder = '', label, onPick, minChars = 0 }) {
  const listId = uid('suggest');
  let active = -1;
  let ticket = 0;
  let timer;
  const list = h('ul', { class: 'combo-list', id: listId, role: 'listbox', hidden: true });
  const input = h('input', {
    id, type: 'text', value, placeholder, autocomplete: 'off', role: 'combobox', 'aria-label': label,
    'aria-expanded': 'false', 'aria-controls': listId, 'aria-autocomplete': 'list',
    oninput: () => schedule(), onfocus: () => schedule(), onblur: () => close(), onkeydown: (e) => key(e),
  });

  const items = () => [...list.children];
  function schedule() {
    clearTimeout(timer);
    timer = setTimeout(refresh, DEBOUNCE_MS);
  }
  async function refresh() {
    const mine = ++ticket;
    const text = input.value.trim();
    const names = text.length < minChars ? [] : await Promise.resolve(lookup(text)).catch(() => []);
    if (mine !== ticket) return; // a newer keystroke is already being looked up
    setChildren(list, names.map((n) => h('li', { role: 'option', 'aria-selected': 'false',
      onmousedown: (e) => { e.preventDefault(); choose(n); } }, n)));  // mousedown: blur would close the list before a click
    list.hidden = names.length === 0;
    input.setAttribute('aria-expanded', String(names.length > 0));
    active = -1;
  }
  function close() {
    ticket += 1;
    clearTimeout(timer);
    list.hidden = true;
    input.setAttribute('aria-expanded', 'false');
    active = -1;
  }
  function choose(name) {
    input.value = name;
    close();
    onPick?.(name);
  }
  function key(e) {
    const count = items().length;
    if (e.key === 'Escape') return close();
    if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && count) {
      e.preventDefault();
      active = (active + (e.key === 'ArrowDown' ? 1 : -1) + count) % count;
      items().forEach((li, i) => li.setAttribute('aria-selected', String(i === active)));
    } else if (e.key === 'Enter' && active >= 0) {
      e.preventDefault(); // pick the suggestion instead of submitting the form
      choose(items()[active].textContent);
    }
  }
  return { element: h('span', { class: 'combo' }, input, list), input };
}
