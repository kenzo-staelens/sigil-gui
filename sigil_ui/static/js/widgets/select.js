import { h } from '../dom.js';

export function select(spec, value, emit, ctx, id) {
  const options = spec.options ?? ctx.options?.[spec.options_source] ?? [];
  const known = options.includes(value) || value === undefined;
  return h('select', {
    id, onchange: (e) => emit(e.target.value === '' ? undefined : e.target.value),
  },
    h('option', { value: '' }, spec.default != null ? `(default: ${spec.default})` : '(not set)'),
    !known && h('option', { value, selected: true }, `${value} (unknown)`),
    options.map((o) => h('option', { value: o, selected: o === value }, o)));
}
