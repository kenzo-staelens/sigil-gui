import { h } from '../dom.js';

export function text(spec, value, emit, _ctx, id) {
  return h('input', {
    id, type: 'text', value: value ?? '', autocomplete: 'off', spellcheck: false, class: spec.mono ? 'mono' : undefined,
    placeholder: spec.default != null ? String(spec.default) : '',
    oninput: (e) => emit(e.target.value === '' ? undefined : e.target.value),
  });
}
