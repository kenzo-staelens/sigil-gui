import { h } from '../dom.js';
import { icon } from './icons.js';

/**
 * Explicit "find" form (design doc 5.3): runs on Enter or the button, never per keystroke; emptying the box
 * (also the native clear) calls onFind('') right away because clearing is not a query.
 */
export function findForm({ label, placeholder, value = '', onFind }) {
  let applied = value;
  const run = (text) => { applied = text; onFind(text); };
  const input = h('input', { type: 'search', placeholder, 'aria-label': label, value,
    oninput: () => { if (!input.value && applied) run(''); } });
  const element = h('form', { class: 'search-form', role: 'search',
    onsubmit: (event) => { event.preventDefault(); run(input.value.trim()); } },
  input, h('button', { type: 'submit' }, 'Find'));
  return { element, input };
}

/** Previous / next pager, hidden when there is a single page. */
export function pager(page, pages, go) {
  return h('div', { class: 'pager', hidden: pages <= 1 },
    h('button', { type: 'button', disabled: page <= 1, onclick: () => go(page - 1) }, icon('chevron-left'), 'Previous'),
    h('span', { class: 'muted' }, `Page ${page} of ${pages}`),
    h('button', { type: 'button', disabled: page >= pages, onclick: () => go(page + 1) }, 'Next', icon('chevron-right')));
}

export const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
