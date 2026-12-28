import { h } from '../dom.js';

/** `inherit`: tick which of this sigil's declared dependencies to inherit from. */
export function dependencyPicks(spec, value, emit, ctx, id) {
  const available = ctx.options?.dependencies ?? [];
  const selected = new Set(Array.isArray(value) ? value : []);
  const names = [...new Set([...available, ...selected])];
  const commit = () => emit(selected.size ? [...selected] : undefined);
  if (!names.length) {
    return h('div', { id, class: 'help' }, 'No dependencies.');
  }
  return h('div', { class: 'picks', id }, names.map((name) => h('label', {},
    h('input', {
      type: 'checkbox', checked: selected.has(name),
      onchange: (e) => { e.target.checked ? selected.add(name) : selected.delete(name); commit(); },
    }),
    name,
    !available.includes(name) && h('span', { class: 'chip chip-warn' }, 'not in depends'))));
}
