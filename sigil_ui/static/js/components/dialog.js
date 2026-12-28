import { h } from '../dom.js';
import { track } from './popups.js';

/**
 * A Cancel button that is not a submit button. Pressing Enter in a field submits through the first
 * submit button of the form, so a submit-type Cancel placed before the confirm button silently cancelled the dialog.
 */
export const cancelButton = (label = 'Cancel') =>
  h('button', { type: 'button', value: 'cancel', onclick: (event) => event.target.closest('dialog').close('cancel') }, label);

/** Show a <dialog> modally; resolves with its returnValue once closed. Esc closes it (the browser's cancel). */
export function open(dialog) {
  return new Promise((resolve) => {
    dialog.addEventListener('close', () => { dialog.remove(); resolve(dialog.returnValue); });
    document.body.append(dialog);
    dialog.showModal();
    track({ native: true, isOpen: () => dialog.open });
  });
}

export async function confirmDialog(message, { title = 'Are you sure?', confirmLabel = 'Confirm', danger = false } = {}) {
  const dialog = h('dialog', { 'aria-labelledby': 'dlg-title' },
    h('form', { method: 'dialog' },
      h('h2', { id: 'dlg-title' }, title),
      message && h('p', { class: 'muted' }, message),
      h('div', { class: 'dialog-actions' },
        cancelButton(),
        h('button', { value: 'ok', class: danger ? 'btn-danger' : 'btn-primary', autofocus: true }, confirmLabel))));
  return (await open(dialog)) === 'ok';
}

function buildField(field, id) {
  const control = field.type === 'select'
    ? h('select', { id, name: field.key }, field.options.map((o) =>
        h('option', { value: o.value, selected: o.value === field.value }, o.label)))
    : h('input', { id, name: field.key, type: field.secret ? 'password' : 'text', value: field.value ?? '', autocomplete: field.secret ? 'new-password' : 'off' });
  const error = h('div', { class: 'error', id: `${id}-err` });
  control.setAttribute('aria-describedby', `${id}-err`);
  return { control, error, row: h('div', { class: 'field' },
    h('label', { for: id }, field.label), control,
    field.hint && h('div', { class: 'help' }, field.hint), error) };
}

/**
 * Ask for a few values. fields: [{key, label, type?, options?, value?, hint?, validate?, secret?}].
 * Resolves to {key: value} or null when cancelled.
 */
export async function formDialog({ title, fields, submitLabel = 'Create' }) {
  const built = fields.map((field, i) => ({ field, ...buildField(field, `dlg-${i}`) }));
  const form = h('form', { method: 'dialog' }, h('h2', {}, title),
    built.map((b) => b.row),
    h('div', { class: 'dialog-actions' },
      cancelButton(),
      h('button', { value: 'ok', class: 'btn-primary' }, submitLabel)));
  const dialog = h('dialog', {}, form);
  form.addEventListener('submit', (event) => {
    if (event.submitter?.value !== 'ok') return;
    let ok = true;
    for (const { field, control, error } of built) {
      const message = field.validate?.(control.value) ?? '';
      error.textContent = message;
      control.classList.toggle('invalid', Boolean(message));
      ok &&= !message;
    }
    if (!ok) event.preventDefault();
  });
  queueMicrotask(() => built[0]?.control.focus());
  if ((await open(dialog)) !== 'ok') return null;
  return Object.fromEntries(built.map(({ field, control }) => [field.key, field.secret ? control.value : control.value.trim()]));
}
