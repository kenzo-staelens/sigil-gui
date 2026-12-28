import { h } from '../dom.js';

export function textarea(spec, value, emit, _ctx, id) {
  const el = h('textarea', {
    id, rows: 2, value: value ?? '',
    oninput: (e) => emit(e.target.value === '' ? undefined : e.target.value),
  });
  return el;
}
