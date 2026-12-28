import { h, setChildren } from '../dom.js';
import { LIMITS, describeError, issuesApi } from '../issues-api.js';
import { cancelButton, confirmDialog, formDialog, open } from './dialog.js';
import { labelPill } from './issue-labels.js';

const DEFAULT_SWATCH = '#8d96a0'; // shown for a label without its own colour; saving a colour sets one

/**
 * Label catalogue of one sigil: colour, description, rename, delete. Rows with can_edit are editable; the server's
 * 403 is shown inline (not a crash). Resolves when the dialog closes.
 */
export function manageLabelsDialog(sigil) {
  const message = h('div', { class: 'banner banner-error', role: 'alert', hidden: true });
  const rows = h('ul', { class: 'label-admin-list' });
  let labels = [];

  const note = (error) => {
    message.textContent = error.status === 403 ? 'You cannot change labels on this sigil.' : describeError(error);
    message.hidden = false;
  };
  async function load() {
    try {
      labels = await issuesApi.labels(sigil);
      draw();
    } catch (error) {
      note(error);
    }
  }
  async function act(call) {
    message.hidden = true;
    try {
      await call();
      await load();
    } catch (error) {
      note(error);
    }
  }

  async function rename(entry) {
    const values = await formDialog({ title: `Rename “${entry.name}”`, submitLabel: 'Rename', fields: [{
      key: 'name', label: 'Label name', value: entry.name,
      validate: (v) => (!v.trim() ? 'Give the label a name.' : v.trim().length > LIMITS.label ? `At most ${LIMITS.label} characters.` : ''),
    }] });
    if (values && values.name !== entry.name) act(() => issuesApi.renameLabel(sigil, entry.name, values.name));
  }

  async function remove(entry) {
    const sure = await confirmDialog(`“${entry.name}” is removed from every issue of this sigil.`,
      { title: 'Delete label?', confirmLabel: 'Delete', danger: true });
    if (sure) act(() => issuesApi.deleteLabel(sigil, entry.name));
  }

  // each row carries its own can_edit: rows the viewer may not change show their values read-only
  const row = (entry) => h('li', { class: 'label-admin-row' },
    h('input', { type: 'color', value: entry.color ?? DEFAULT_SWATCH, 'aria-label': `Colour of ${entry.name}`,
      disabled: !entry.can_edit,
      onchange: (event) => act(() => issuesApi.saveLabel(sigil, entry.name, { color: event.target.value })) }),
    h('div', { class: 'label-admin-name' }, labelPill(entry.name, { [entry.name]: entry.color }),
      h('span', { class: 'muted' }, `${entry.count_open} open`)),
    h('input', { type: 'text', maxLength: LIMITS.description, value: entry.description ?? '', placeholder: 'Description',
      'aria-label': `Description of ${entry.name}`, readOnly: !entry.can_edit,
      onchange: (event) => act(() => issuesApi.saveLabel(sigil, entry.name, { description: event.target.value.trim() })) }),
    entry.can_edit && h('div', { class: 'label-admin-actions' },
      h('button', { type: 'button', onclick: () => rename(entry) }, 'Rename'),
      h('button', { type: 'button', class: 'btn-danger', onclick: () => remove(entry) }, 'Delete')));

  function draw() {
    setChildren(rows, labels.length ? labels.map(row)
      : h('li', { class: 'muted label-admin-empty' }, 'No labels yet.'));
  }

  // no <form>: Enter in a field must not close the dialog
  const dialog = h('dialog', { class: 'label-dialog', 'aria-labelledby': 'label-dialog-title' },
    h('div', { class: 'label-dialog-body' }, h('h2', { id: 'label-dialog-title' }, 'Manage labels'), message, rows),
    h('div', { class: 'dialog-actions' }, cancelButton('Close')));
  load();
  return open(dialog);
}
