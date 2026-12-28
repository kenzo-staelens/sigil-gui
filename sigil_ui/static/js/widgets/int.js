import { h } from '../dom.js';

export function int(spec, value, emit, _ctx, id) {
  return h('input', {
    id, type: 'number', step: 1, value: value ?? '',
    placeholder: spec.default != null ? String(spec.default) : '',
    oninput: (e) => emit(e.target.value === '' ? undefined : Number(e.target.value)),
  });
}
