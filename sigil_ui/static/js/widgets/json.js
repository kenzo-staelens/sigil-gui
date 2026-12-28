import { h } from '../dom.js';

/** Fallback for shapes without a dedicated widget; edits raw JSON. */
export function json(spec, value, emit, _ctx, id) {
  const error = h('div', { class: 'error' });
  const area = h('textarea', {
    id, rows: 3, class: 'code', spellcheck: false,
    value: value === undefined ? '' : JSON.stringify(value, null, 2),
    oninput: (e) => {
      const raw = e.target.value.trim();
      try {
        emit(raw === '' ? undefined : JSON.parse(raw));
        error.textContent = '';
        area.classList.remove('invalid');
      } catch (err) {
        error.textContent = `Not valid JSON: ${err.message}`;
        area.classList.add('invalid');
      }
    },
  });
  return h('div', {}, area, error);
}
