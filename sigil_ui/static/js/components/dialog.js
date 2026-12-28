import { h, uid } from '../dom.js';
import { track } from './popups.js';

/**
 * A Cancel button that is not a submit button. Pressing Enter in a field submits through the first
 * submit button of the form, so a submit-type Cancel placed before the confirm button silently cancelled the dialog.
 */
export const cancelButton = (label = 'Cancel') =>
  h('button', { type: 'button', value: 'cancel', onclick: (event) => event.target.closest('dialog').close('cancel') }, label);

/**
 * The shell of a custom dialog: `dialog > form[method=dialog] > h2 + body + .dialog-actions`, with a unique title id.
 * Returns {dialog, form}; the caller attaches its submit handling to `form`.
 */
export function dialogShell({ title, body, actions, dialogProps = {}, formProps = {} }) {
  const titleId = uid('dlg-title');
  const form = h('form', { method: 'dialog', ...formProps }, h('h2', { id: titleId }, title), body, h('div', { class: 'dialog-actions' }, actions));
  return { form, dialog: h('dialog', { 'aria-labelledby': titleId, ...dialogProps }, form) };
}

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
  const { dialog } = dialogShell({
    title,
    body: message && h('p', { class: 'muted' }, message),
    actions: [cancelButton(), h('button', { value: 'ok', class: danger ? 'btn-danger' : 'btn-primary', autofocus: true }, confirmLabel)],
  });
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
  const { dialog, form } = dialogShell({
    title,
    body: built.map((b) => b.row),
    actions: [cancelButton(), h('button', { value: 'ok', class: 'btn-primary' }, submitLabel)],
  });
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
