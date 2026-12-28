import { h } from '../dom.js';
import { icon } from './icons.js';

const AUTO_DISMISS_MS = 5000;

export function toast(message, kind = 'info') {
  const region = document.getElementById('toasts');
  const el = h('div', { class: `toast toast-${kind}` },
    h('span', {}, message),
    h('button', { type: 'button', 'aria-label': 'Dismiss', onclick: () => el.remove() }, icon('x', { size: 14 })));
  region.append(el);
  // errors stay until dismissed; they usually need to be read
  if (kind !== 'error') setTimeout(() => el.remove(), AUTO_DISMISS_MS);
}

export const toastError = (error) => toast(error.message ?? String(error), 'error');
