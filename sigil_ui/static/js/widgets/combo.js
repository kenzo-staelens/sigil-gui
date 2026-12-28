import { h, setChildren, uid } from '../dom.js';
import { formatLoose, parseLoose } from './loose.js';

/**
 * Free text with suggestions (nargs: ? * + or a number; script: existing modules).
 * Own dropdown instead of <datalist>: browsers anchor datalist popups badly inside scrolled/transformed panels.
 */
export function combo(spec, value, emit, ctx, id) {
  const listId = uid('options');
  const options = spec.options ?? ctx.options?.[spec.options_source] ?? [];
  let active = -1;
  const list = h('ul', { class: 'combo-list', id: listId, role: 'listbox', hidden: true });
  const input = h('input', {
    id, type: 'text', value: formatLoose(value), autocomplete: 'off', role: 'combobox',
    'aria-expanded': 'false', 'aria-controls': listId, 'aria-autocomplete': 'list',
    oninput: (e) => { emit(parseLoose(e.target.value)); open(); },
    onfocus: () => open(true),
    onblur: () => close(),
    onkeydown: (e) => key(e),
  });

  const items = () => [...list.children];
  const highlight = (index) => {
    active = index;
    items().forEach((li, i) => li.setAttribute('aria-selected', String(i === index)));
  };
  function close() {
    list.hidden = true;
    input.setAttribute('aria-expanded', 'false');
    active = -1;
  }
  function open(showAll = false) {
    const typed = input.value.trim().toLowerCase();
    const shown = options.filter((o) => showAll || String(o).toLowerCase().includes(typed));
    setChildren(list, shown.map((o) => h('li', {
      role: 'option', 'aria-selected': 'false',
      // mousedown, not click: the input's blur would close the list first
      onmousedown: (e) => { e.preventDefault(); choose(o); },
    }, o)));
    list.hidden = shown.length === 0;
    input.setAttribute('aria-expanded', String(shown.length > 0));
    active = -1;
  }
  function choose(option) {
    input.value = formatLoose(option);
    emit(parseLoose(input.value));
    close();
  }
  function key(e) {
    const count = items().length;
    if (e.key === 'Escape') return close();
    if (list.hidden && e.key === 'ArrowDown') return open(true);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      highlight((active + (e.key === 'ArrowDown' ? 1 : -1) + count) % count);
    } else if (e.key === 'Enter' && active >= 0) {
      e.preventDefault();
      choose(options.filter((o) => list.children[active]?.textContent === String(o))[0]);
    }
  }

  return h('span', { class: 'combo' }, input, list);
}
