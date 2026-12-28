import { h, uid } from '../dom.js';
import { icon } from './icons.js';
import { formDialog } from './dialog.js';
import { createWidget } from '../widgets/index.js';
import { formatLoose, parseLoose } from '../widgets/loose.js';

function setKey(data, key, value) {
  if (value === undefined) delete data[key];
  else data[key] = value;
}

function fieldRow(spec, data, ctx, onChange) {
  const id = uid('f');
  const isBool = spec.widget === 'bool';
  const helpId = `${id}-help`;
  const widget = createWidget(spec, data[spec.key], (value) => {
    setKey(data, spec.key, value);
    onChange(spec.key);
  }, ctx, id);
  widget.setAttribute?.('aria-describedby', helpId);
  const label = h('label', { for: id }, spec.label, spec.required && h('span', { class: 'req', 'aria-hidden': 'true' }, '*'));
  const help = spec.help && h('div', { class: 'help', id: helpId }, spec.help);
  return h('div', { class: isBool ? 'field field-bool' : 'field', 'data-key': spec.key },
    isBool ? [widget, label, help] : [label, widget, help]);
}

/** Properties present in the data that no schema field describes (sigil/argparse additions). */
function extrasEditor(data, knownKeys, onChange) {
  const root = h('div', { class: 'list-widget' });
  const render = () => {
    const keys = Object.keys(data).filter((k) => !knownKeys.has(k));
    root.replaceChildren(
      ...keys.map((key) => h('div', { class: 'extras-row' },
        h('input', { type: 'text', value: key, 'aria-label': 'Property name', disabled: true }),
        h('input', {
          type: 'text', value: formatLoose(data[key]), 'aria-label': `Value of ${key}`, spellcheck: false,
          oninput: (e) => { setKey(data, key, parseLoose(e.target.value) ?? ''); onChange(key); },
        }),
        h('button', { type: 'button', class: 'btn-icon', 'aria-label': `Remove ${key}`,
          onclick: () => { delete data[key]; onChange(key); render(); } }, icon('x', { size: 14 })))),
      h('div', {}, h('button', { type: 'button', onclick: addProperty }, icon('plus'), 'Add property')));
  };
  const addProperty = async () => {
    const answer = await formDialog({
      title: 'Add property',
      submitLabel: 'Add',
      fields: [{
        key: 'name', label: 'Property name', hint: 'Passed through to argparse.',
        validate: (v) => (!v.trim() ? 'Required' : v.trim() in data ? 'Already set' : ''),
      }],
    });
    if (!answer) return;
    const name = answer.name;
    data[name] = '';
    onChange(name);
    render();
  };
  render();
  return root;
}

/**
 * Render a schema-driven form over `data` (mutated in place).
 * fields: FieldSpec[] from /api/schema; ctx: {options: {...}} for dynamic option lists.
 * `applies_to` fields follow data.action, so irrelevant argparse options stay hidden.
 */
export function renderForm({ fields: schemaFields, data, ctx = {}, onChange = () => {}, hidden = [], extras = true, mono = [] }) {
  // mono: keys whose inputs take the monospace identifier style (names, flags, versions)
  const fields = schemaFields.map((f) => (mono.includes(f.key) ? { ...f, mono: true } : f));
  const visible = fields.filter((f) => !hidden.includes(f.key));
  const rows = new Map();
  const refreshVisibility = () => {
    const action = data.action ?? 'store';
    for (const spec of visible) {
      rows.get(spec.key).hidden = Boolean(spec.applies_to) && !spec.applies_to.includes(action);
    }
  };
  const change = (key) => { if (key === 'action') refreshVisibility(); onChange(key); };
  for (const spec of visible) rows.set(spec.key, fieldRow(spec, data, ctx, change));
  refreshVisibility();

  const basic = visible.filter((f) => !f.advanced).map((f) => rows.get(f.key));
  const advanced = visible.filter((f) => f.advanced).map((f) => rows.get(f.key));
  const known = new Set([...fields.map((f) => f.key), ...hidden]);
  return h('div', { class: 'form' }, basic,
    advanced.length > 0 && h('details', { class: 'advanced' },
      h('summary', {}, 'Advanced options'), h('div', { class: 'form' }, advanced)),
    extras && h('details', { class: 'advanced' },
      h('summary', {}, 'Other properties'),
      h('p', { class: 'help' }, 'Written to the file as is.'),
      extrasEditor(data, known, onChange)));
}
