import { h } from '../dom.js';
import { dialogShell, open } from './dialog.js';
import { toast } from './toast.js';

/** The one-time reset link an administrator passes on. Shown once; resolves when the dialog closes. */
export function resetLinkDialog(name, created) {
  const link = `${location.origin}${created.path}`;
  const copy = () => navigator.clipboard?.writeText(link).then(() => toast('Link copied', 'success'), () => toast('Copy failed: select the text and copy it by hand', 'error'));
  const field = h('input', { id: 'reset-link', type: 'text', readOnly: true, class: 'mono', value: link, onfocus: (e) => e.target.select() });
  const { dialog } = dialogShell({
    title: `Reset link for ${name}`,
    body: [
      h('div', { class: 'field' }, h('label', { for: 'reset-link' }, 'Link'),
        h('div', { class: 'list-row' }, field, h('button', { type: 'button', onclick: copy }, 'Copy'))),
      h('div', { class: 'help' }, 'Valid 24 hours, works once. Signs them out.'),
    ],
    actions: h('button', { value: 'ok', class: 'btn-primary', autofocus: true }, 'Done'),
  });
  return open(dialog);
}
