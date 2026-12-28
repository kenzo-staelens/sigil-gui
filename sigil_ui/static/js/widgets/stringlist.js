import { h, setChildren } from '../dom.js';
import { icon } from '../components/icons.js';

/** Ordered list of strings with add/remove (flags, requirements, aliases...). */
export function stringlist(spec, value, emit, _ctx, id) {
  let items = Array.isArray(value) ? [...value] : (value ? [String(value)] : []);
  const root = h('div', { class: 'list-widget', id });
  const commit = () => emit(items.length ? items.filter((i) => i !== '') : undefined);

  const render = (focusIndex) => {
    setChildren(root,
      items.map((item, i) => h('div', { class: 'list-row' },
        h('input', {
          type: 'text', value: item, spellcheck: false, autocomplete: 'off', class: spec.mono ? 'mono' : undefined,
          'aria-label': `${spec.label} ${i + 1}`,
          oninput: (e) => { items[i] = e.target.value; commit(); },
          onkeydown: (e) => { if (e.key === 'Enter') { e.preventDefault(); add(); } },
        }),
        h('button', {
          type: 'button', class: 'btn-icon', 'aria-label': `Remove ${spec.label} ${i + 1}`,
          onclick: () => { items.splice(i, 1); commit(); render(); },
        }, icon('x', { size: 14 })))),
      h('div', {}, h('button', { type: 'button', onclick: add }, icon('plus'), `Add ${spec.label.toLowerCase()}`)));
    if (focusIndex !== undefined) root.querySelectorAll('input')[focusIndex]?.focus();
  };
  function add() { items.push(''); render(items.length - 1); }
  render();
  return root;
}
