import { h } from '../dom.js';

/** Only writes the key when it differs from argparse/sigil's default. */
export function bool(spec, value, emit, _ctx, id) {
  const fallback = spec.default ?? false;
  return h('input', {
    id, type: 'checkbox', checked: value ?? fallback,
    onchange: (e) => emit(e.target.checked === fallback ? undefined : e.target.checked),
  });
}
