import { confirmDialog } from '../../components/dialog.js';
import { renderForm } from '../../components/form.js';
import { h } from '../../dom.js';
import { icon } from '../../components/icons.js';
import { ArgsEditor } from './args-editor.js';
import { DEP_PREFIX } from './command-graph.js';

const HIDDEN_COMMAND_KEYS = ['args', 'parent'];
// what most people touch; everything else folds into "Command settings"
const ESSENTIAL_COMMAND_KEYS = ['name', 'script', 'description'];

function emptyInspector() {
  return h('div', { class: 'form' }, h('h2', {}, 'Command editor'),
    h('p', { class: 'muted' }, 'Select a command.'));
}

function dependencyInspector(draft, name, actions) {
  const users = Object.keys(draft.commands).filter((k) => (draft.def(k).inherit ?? []).includes(name));
  return h('div', { class: 'form' }, h('h2', {}, name), h('span', { class: 'chip' }, 'dependency'),
    users.length && h('p', { class: 'muted' }, `Inherited by: ${users.map((k) => draft.nameOf(k)).join(', ')}`),
    h('a', { class: 'btn', href: `#/sigil/${encodeURIComponent(name)}` }, 'Open this sigil'),
    h('button', { type: 'button', class: 'btn-danger', onclick: () => actions.removeDependency(name) }, 'Remove dependency'));
}

function commandInspector(draft, schema, key, actions, reveal) {
  const def = draft.def(key);
  const ctx = { options: { scripts: draft.scriptModules(), dependencies: draft.dependencies() } };
  const notify = (kind) => draft.emit(kind);
  const args = Array.isArray(def.args) ? def.args : (def.args = def.args ? [def.args] : []);
  return h('div', { class: 'form' },
    h('div', { class: 'inspector-head' },
      h('h2', {}, def.name ?? key), h('span', { class: 'chip mono' }, key),
      h('div', { class: 'inspector-actions' },
        h('button', { type: 'button', onclick: () => actions.addSubcommand(key) }, icon('plus'), 'Subcommand'),
        key !== 'root' && h('button', { type: 'button', class: 'btn-danger', onclick: () => actions.deleteCommand(key) }, 'Delete'))),
    key === 'root' && h('div', { class: 'banner banner-warn' },
      'The root command\'s name is this sigil\'s identity: renaming it renames the sigil in the repository on save. Other sigils that depend on the old name must be updated.'),
    renderForm({
      fields: schema.command.filter((f) => ESSENTIAL_COMMAND_KEYS.includes(f.key)), data: def, ctx,
      extras: false, onChange: () => notify('content'),
    }),
    h('h3', {}, 'Arguments'),
    new ArgsEditor({ items: args, schema, ctx, onChange: notify, reveal }).element,
    h('details', { class: 'section' },
      h('summary', {}, 'Command settings'),
      renderForm({
        fields: schema.command, data: def, ctx, hidden: [...HIDDEN_COMMAND_KEYS, ...ESSENTIAL_COMMAND_KEYS],
        onChange: () => notify('content'),
      })));
}

/** Right-hand panel of the commands tab; `selection` is a node id or null. */
export function renderInspector(draft, schema, selection, actions, reveal) {
  if (!selection) return emptyInspector();
  if (selection.startsWith(DEP_PREFIX)) return dependencyInspector(draft, selection.slice(DEP_PREFIX.length), actions);
  if (!draft.def(selection)) return emptyInspector();
  return commandInspector(draft, schema, selection, actions, reveal);
}

export const confirmDeletion = (draft, key) => {
  const subs = draft.subtreeKeys(key).length - 1;
  return confirmDialog(
    subs > 0 ? `Delete "${draft.nameOf(key)}" and its ${subs} subcommand${subs === 1 ? '' : 's'}?` : `Delete "${draft.nameOf(key)}"?`,
    { title: 'Delete command', confirmLabel: 'Delete', danger: true });
};
