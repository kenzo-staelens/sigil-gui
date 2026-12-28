import { h } from '../dom.js';
import { formatLoose, parseLoose } from './loose.js';

/** Free value: text, number, true/false, null or a JSON list. */
export function any(spec, value, emit, _ctx, id) {
  return h('input', {
    id, type: 'text', value: formatLoose(value), autocomplete: 'off', spellcheck: false,
    placeholder: 'text, 42, true, ["a","b"]',
    oninput: (e) => emit(parseLoose(e.target.value)),
  });
}
