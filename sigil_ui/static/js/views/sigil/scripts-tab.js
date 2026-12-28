import { api } from '../../api.js';
import { CodeEditor } from '../../components/code-editor.js';
import { confirmDialog, formDialog } from '../../components/dialog.js';
import { icon } from '../../components/icons.js';
import { toast } from '../../components/toast.js';
import { h, setChildren } from '../../dom.js';

// a file inside a directory (top level files are the sigil's own and not edited here)
const PATH_RE = /^[\w.-]+(\/[\w.-]+)+$/;
const HELPER_STUB = '# sigil-ui: helper\n';
const CHECK_DELAY_MS = 400;
const LANGUAGES = { py: 'python', yml: 'yaml', yaml: 'yaml', json: 'yaml' };

const extensionOf = (path) => path.split('.').pop().toLowerCase();
const isPython = (path) => extensionOf(path) === 'py';

/** Files of the sigil (scripts, helpers, data), plus one-click creation of scripts commands refer to but lack. */
export class ScriptsTab {
  constructor(draft, schema) {
    this.draft = draft;
    this.stub = schema.templates.script;
    this.current = null;
    this.list = h('div', { class: 'script-list' });
    this.editor = h('div', { class: 'script-editor' });
    this.element = h('div', { class: 'scripts' }, h('aside', {}, this.list), this.editor);
    draft.subscribe((kind) => ['reset', 'scripts', 'structure', 'content'].includes(kind) && this.#renderList());
    draft.subscribe((kind) => kind === 'reset' && this.#open(null));
    this.#renderList();
    this.#open(null);
  }

  onShow() { this.#renderList(); }

  #usedBy(path) {
    return Object.keys(this.draft.commands).filter((k) => this.draft.scriptPathOf(k) === path);
  }

  #usage(path, users) {
    if (users.length) return `used by ${users.map((k) => this.draft.nameOf(k)).join(', ')}`;
    if (this.draft.isHelper(path)) return 'imported by other scripts';
    return isPython(path) ? 'unused' : 'data / other';
  }

  #missing() {
    const wanted = new Map();
    for (const key of Object.keys(this.draft.commands)) {
      const path = this.draft.scriptPathOf(key);
      if (path && !(path in this.draft.scripts)) wanted.set(path, [...(wanted.get(path) ?? []), key]);
    }
    return wanted;
  }

  #renderList() {
    const paths = Object.keys(this.draft.scripts).sort();
    const missing = [...this.#missing()];
    setChildren(this.list, 
      h('div', { class: 'script-list-head' }, h('h2', {}, 'Files'),
        h('button', { type: 'button', onclick: () => this.#create() }, icon('plus'), 'New')),
      ...paths.map((path) => {
        const users = this.#usedBy(path);
        return h('button', {
          type: 'button', class: `script-item${path === this.current ? ' active' : ''}`, onclick: () => this.#open(path),
        }, h('span', { class: 'mono' }, path, this.draft.isHelper(path) && h('span', { class: 'chip chip-helper' }, 'helper')),
        h('small', { class: 'muted' }, this.#usage(path, users)));
      }),
      !paths.length && h('p', { class: 'muted' }, 'No files yet.'),
      missing.length > 0 && h('div', { class: 'banner banner-warn' }, h('strong', {}, 'Referenced but missing'),
        missing.map(([path, keys]) => h('div', {}, h('span', { class: 'mono' }, path), ' ',
          h('button', { type: 'button', onclick: () => this.#add(path, isPython(path) ? this.stub : '') }, 'Create stub'),
          h('small', { class: 'muted' }, ` for ${keys.map((k) => this.draft.nameOf(k)).join(', ')}`)))));
  }

  #open(path) {
    this.current = path;
    this.#renderList();
    if (!path || !(path in this.draft.scripts)) {
      return this.editor.replaceChildren(h('div', { class: 'empty' }, 'Select a script.'));
    }
    const status = h('div', { class: 'check-status muted', role: 'status' });
    const area = new CodeEditor({
      lang: LANGUAGES[extensionOf(path)] ?? 'plain', value: this.draft.scripts[path], label: `Contents of ${path}`,
      oninput: (text) => { this.draft.setScript(path, text); this.#scheduleCheck(path, text, status); },
    });
    const helper = this.draft.isHelper(path);
    this.editor.replaceChildren(
      h('div', { class: 'script-editor-head' }, h('h2', { class: 'mono' }, path),
        h('div', { class: 'page-actions' },
          isPython(path) && h('button', {
            type: 'button', 'aria-pressed': String(helper),
            title: 'Imported by other scripts; not offered as a command script.',
            onclick: () => { this.draft.setHelper(path, !helper); this.#open(path); },
          }, helper ? [icon('check'), 'Helper (not a command)'] : 'Mark as helper'),
          h('button', { type: 'button', class: 'btn-danger', onclick: () => this.#delete(path) }, 'Delete'))),
      area.element, isPython(path) && status);
    if (isPython(path)) this.#check(path, this.draft.scripts[path], status);
  }

  /** Public entry for search: show this file. */
  show(path) { this.#open(path); }

  #scheduleCheck(path, text, status) {
    clearTimeout(this.checkTimer);
    if (isPython(path)) this.checkTimer = setTimeout(() => this.#check(path, text, status), CHECK_DELAY_MS);
  }

  async #check(path, text, status) {
    try {
      const problem = await api.checkPython(text);
      if (path !== this.current || !status.isConnected) return;
      status.textContent = problem ? `Line ${problem.line}: ${problem.message}` : 'Syntax OK';
      status.classList.toggle('check-error', Boolean(problem));
    } catch { status.textContent = ''; } // a failed check must never get in the way of editing
  }

  #add(path, text) {
    this.draft.setScript(path, text);
    this.#open(path);
  }

  async #create() {
    const answer = await formDialog({
      title: 'New file', submitLabel: 'Create',
      fields: [
        {
          key: 'path', label: 'Path', value: `${this.draft.view.commands.root?.def.script_dir ?? 'scripts'}/`,
          hint: 'Relative path in a folder, e.g. scripts/run.py',
          validate: (v) => (!PATH_RE.test(v.trim()) ? 'Use a relative path inside a folder.' : v.trim() in this.draft.scripts ? 'Already exists.' : ''),
        },
        {
          key: 'kind', label: 'Start from', type: 'select', value: 'script', options: [
            { value: 'script', label: 'Command script (template)' },
            { value: 'helper', label: 'Helper: blank, imported by other scripts (python)' },
            { value: 'blank', label: 'Blank file' },
          ],
        },
      ],
    });
    if (!answer) return;
    const python = isPython(answer.path);
    const text = { script: python ? this.stub : '', helper: python ? HELPER_STUB : '', blank: '' }[answer.kind];
    this.#add(answer.path, text);
  }

  async #delete(path) {
    const used = this.#usedBy(path);
    const note = used.length ? ` It is used by ${used.map((k) => this.draft.nameOf(k)).join(', ')}.` : '';
    if (!(await confirmDialog(`Delete ${path}?${note}`, { confirmLabel: 'Delete', danger: true }))) return;
    this.draft.deleteScript(path);
    this.#open(null);
    toast(`Removed ${path} (saved on Save)`);
  }
}
