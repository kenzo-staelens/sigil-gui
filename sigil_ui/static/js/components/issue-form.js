import { h, setChildren, uid } from '../dom.js';
import { LIMITS, describeError, issuesApi } from '../issues-api.js';
import { renderMarkdown } from './markdown.js';
import { parseLabels } from './issue-labels.js';

/** Textarea that submits its form on Ctrl/Cmd+Enter. */
export const markdownField = ({ id, value = '', maxLength, rows = 6, label }) =>
  h('textarea', { id, rows, value, maxLength, 'aria-label': label,
    onkeydown: (event) => {
      if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) { event.preventDefault(); event.target.form?.requestSubmit(); }
    } });

/**
 * Markdown textarea with a Write | Preview switch. Returns {element, input, reset}: element goes into the form,
 * input is the textarea (read .value, focus it), reset() returns to Write after a submit. sigil makes #N links work.
 */
export function markdownEditor({ id, value = '', maxLength, rows = 6, label, sigil = null }) {
  const input = markdownField({ id, value, maxLength, rows, label });
  const preview = h('div', { class: 'md-preview', hidden: true });
  const write = h('button', { type: 'button', class: 'md-tab', 'aria-pressed': 'true' }, 'Write');
  const view = h('button', { type: 'button', class: 'md-tab', 'aria-pressed': 'false' }, 'Preview');
  const show = (previewing) => {
    input.hidden = previewing;
    preview.hidden = !previewing;
    write.setAttribute('aria-pressed', String(!previewing));
    view.setAttribute('aria-pressed', String(previewing));
    if (previewing) setChildren(preview, input.value.trim() ? renderMarkdown(input.value, { sigil }) : h('p', { class: 'muted' }, 'Nothing to preview.'));
  };
  write.addEventListener('click', () => show(false));
  view.addEventListener('click', () => show(true));
  const element = h('div', { class: 'md-editor' },
    h('div', { class: 'md-tabs', role: 'group', 'aria-label': `${label} mode` }, write, view),
    input, preview);
  return { element, input, reset: () => show(false) };
}

/** New-issue form. onCreated(detail) after success; onCancel() for the Cancel button (type=button, see dialog.js). */
export function issueForm({ sigil, onCreated, onCancel }) {
  const id = uid('issue');
  const title = h('input', { id: `${id}-title`, type: 'text', maxLength: LIMITS.title, required: true, autocomplete: 'off', 'aria-describedby': `${id}-err` });
  const description = markdownEditor({ id: `${id}-body`, maxLength: LIMITS.body, rows: 10, label: 'Description', sigil });
  const labels = h('input', { id: `${id}-labels`, type: 'text', autocomplete: 'off', placeholder: 'bug, docs' });
  const error = h('div', { class: 'error', id: `${id}-err`, role: 'alert' });
  const submit = h('button', { type: 'submit', class: 'btn-primary' }, 'Create issue');
  const form = h('form', { class: 'issue-form panel panel-body', onsubmit: async (event) => {
    event.preventDefault();
    const parsed = parseLabels(labels.value);
    error.textContent = !title.value.trim() ? 'Give the issue a title.' : parsed.error;
    if (error.textContent) return;
    submit.disabled = true;
    try {
      onCreated(await issuesApi.create(sigil, { title: title.value.trim(), body: description.input.value, labels: parsed.labels }));
    } catch (e) {
      error.textContent = describeError(e); // keep what was typed
      submit.disabled = false;
    }
  } },
  h('h2', {}, 'New issue'),
  h('div', { class: 'field' }, h('label', { for: `${id}-title` }, 'Title', h('span', { class: 'req' }, '*')), title),
  h('div', { class: 'field' }, h('label', { for: `${id}-body` }, 'Description'), description.element),
  h('div', { class: 'field' }, h('label', { for: `${id}-labels` }, 'Labels'), labels,
    h('div', { class: 'help' }, `Max ${LIMITS.labels}, comma separated.`)),
  error,
  h('div', { class: 'dialog-actions' },
    h('button', { type: 'button', onclick: onCancel }, 'Cancel'), submit));
  queueMicrotask(() => title.focus());
  return form;
}
