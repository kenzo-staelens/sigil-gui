import { confirmDialog, formDialog } from '../../components/dialog.js';
import { NodeEditor } from '../../components/node-editor.js';
import { track } from '../../components/popups.js';
import { toast } from '../../components/toast.js';
import { h, setChildren } from '../../dom.js';
import { preferences } from '../../preferences.js';
import { ARG_KINDS } from './args-editor.js';
import { DEP_PREFIX, buildCommandGraph, connectionProblem, parseArgId } from './command-graph.js';
import { confirmDeletion, renderInspector } from './inspector.js';

const CHILD_OFFSET = { x: 320, y: 150 };
const SHOW_ARGS_KEY = 'sigil-ui-show-args';
const NARROW = window.matchMedia('(max-width: 900px)'); // the bottom sheet exists only on narrow screens (css/layout.css)

/** Command tree as a node graph plus an inspector for the selected command. */
export class CommandsTab {
  constructor(draft, schema, storageKey, repositoryNames = () => []) {
    this.draft = draft;
    this.repositoryNames = repositoryNames;
    this.schema = schema;
    const stored = localStorage.getItem(SHOW_ARGS_KEY); // your last toggle wins; the account preference is only the starting point
    this.showArgs = stored === null ? preferences.show_arguments : stored === '1';
    this.inspector = h('div');
    // narrow screens: the side pane is a bottom sheet, opened by selecting a node, closed by this button
    const close = h('a', { href: '#', role: 'button', class: 'btn sheet-close', 'aria-label': 'Close inspector', // a link: the read-only lock disables <button>s
      onclick: (e) => { e.preventDefault(); this.#closeSheet(); },
      onkeydown: (e) => { if (e.key === ' ') { e.preventDefault(); this.#closeSheet(); } } }, 'Close');
    const stage = h('div', { class: 'pane-main' });
    this.element = h('div', { class: 'split split-sheet' }, stage,
      h('div', { class: 'pane-side', role: 'region', 'aria-label': 'Inspector' }, close, this.inspector));
    // Esc closes the sheet and puts focus back on the node that opened it (selection unchanged, so no reopen)
    this.sheet = {
      isOpen: () => NARROW.matches && this.element.classList.contains('sheet-open'),
      close: () => { this.#closeSheet(); this.editor.nodeEls.get(this.editor.selection?.id)?.focus(); },
    };
    this.editor = new NodeEditor(stage, {
      storageKey,
      canConnect: (candidate) => connectionProblem(draft, candidate),
      onConnect: (c) => this.#connect(c),
      onDelete: (sel) => this.#deleteSelection(sel),
      onSelect: (sel, { keyboard }) => {
        this.element.classList.toggle('sheet-open', sel?.type === 'node');
        if (sel?.type === 'node') track(this.sheet);
        this.#renderInspector();
        this.#updateTrace();
        // Enter opens the sheet and moves focus into it; a pointer click does not
        if (keyboard && NARROW.matches && sel?.type === 'node') this.inspector.querySelector('input, textarea, select')?.focus();
      },
      onDropEmpty: (drop) => this.#createFromDrop(drop),
      onCreate: (pos) => this.addCommand(draft.commands.root ? 'root' : undefined, pos),
      onReject: (reason) => toast(reason, 'error'),
    });
    const toggle = h('input', { type: 'checkbox', id: 'show-args', checked: this.showArgs, onchange: () => {
      this.showArgs = toggle.checked;
      localStorage.setItem(SHOW_ARGS_KEY, toggle.checked ? '1' : '0');
      this.#refreshGraph();
    } });
    this.editor.addControl(h('label', { class: 'ne-toggle', for: 'show-args' }, toggle, 'Show arguments'));
    this.actions = {
      addSubcommand: (key) => this.addCommand(key),
      deleteCommand: (key) => this.#deleteCommand(key),
      removeDependency: (name) => draft.removeDependency(name),
    };
    draft.subscribe((kind) => this.#onDraftChange(kind));
    this.#refreshGraph();
    this.#renderInspector();
  }

  #closeSheet() {
    this.element.classList.remove('sheet-open');
  }

  onShow() {
    this.editor.refresh();
    if (!this.fitted) { this.editor.fit(); this.fitted = true; }
  }

  /** Raw id of the selected node (a command key, `dep:<name>` or `arg:<key>:<index>`). */
  get selectedNode() {
    return this.editor.selection?.type === 'node' ? this.editor.selection.id : null;
  }

  /** The command (or dependency) the inspector shows: an argument node stands for its command. */
  get selectedId() {
    const node = this.selectedNode;
    return parseArgId(node)?.key ?? node;
  }

  /** Jump to a command (and one of its arguments, as an index path): used by search. */
  reveal(key, argPath) {
    this.pendingReveal = argPath;
    this.editor.select({ type: 'node', id: key });
    this.#renderInspector();
    this.editor.focusNode(key);
  }

  #onDraftChange(kind) {
    if (kind === 'content') return this.#refreshGraph(); // keep inspector inputs focused
    if (['structure', 'manifest', 'reset'].includes(kind)) {
      this.#refreshGraph();
      this.#renderInspector();
    }
  }

  #refreshGraph() {
    this.editor.setGraph(buildCommandGraph(this.draft, { showArgs: this.showArgs }));
    this.#updateTrace();
  }

  /** Highlight root -> selected command (tree edges only). */
  #updateTrace() {
    const nodes = [];
    const edges = [];
    const arg = parseArgId(this.selectedNode);
    if (arg) { nodes.push(this.selectedNode); edges.push(`argedge:${arg.key}:${arg.index}`); }
    for (let key = this.selectedId; key && this.draft.def(key) && !nodes.includes(key); key = this.draft.parentOf(key)) {
      nodes.push(key);
      if (this.draft.parentOf(key)) edges.push(`tree:${key}`);
    }
    this.editor.setTrace(nodes.length > 1 ? { nodes, edges } : {});
  }
  #renderInspector() {
    const arg = parseArgId(this.selectedNode);
    const reveal = this.pendingReveal ?? (arg ? [arg.index] : undefined);
    this.pendingReveal = undefined;
    setChildren(this.inspector, renderInspector(this.draft, this.schema, this.selectedId, this.actions, reveal));
  }

  #connect({ from, to, kind }) {
    if (kind === 'tree') this.draft.setParent(to.node, from.node);
    else this.draft.addInherit(from.node, to.node.slice(DEP_PREFIX.length));
  }

  async #deleteCommand(key) {
    if (key === 'root') return toast('The root command cannot be deleted.', 'error');
    if (await confirmDeletion(this.draft, key)) this.draft.deleteSubtree(key);
  }

  async #deleteArgument({ key, index }) {
    if (await confirmDialog('Remove this argument?', { confirmLabel: 'Remove', danger: true })) this.draft.removeArg(key, index);
  }

  #deleteSelection(sel) {
    if (sel.type === 'node' && parseArgId(sel.id)) return this.#deleteArgument(parseArgId(sel.id));
    if (sel.type === 'node' && sel.id.startsWith(DEP_PREFIX)) return this.draft.removeDependency(sel.id.slice(DEP_PREFIX.length));
    if (sel.type === 'node') return this.#deleteCommand(sel.id);
    const [kind, key, name] = sel.id.split(':');
    if (kind === 'tree') this.draft.setParent(key, undefined);
    if (kind === 'inherit') this.draft.removeInherit(key, name);
  }

  async addCommand(defaultParent = this.selectedId, pos) {
    const keys = Object.keys(this.draft.commands);
    const parentOptions = [{ value: '', label: '(none, attach later)' },
      ...keys.map((k) => ({ value: k, label: `${this.draft.nameOf(k)}  [${k}]`, selected: k === defaultParent }))];
    const answer = await formDialog({
      title: 'Add command', submitLabel: 'Add',
      fields: [
        { key: 'name', label: 'Name', validate: (v) => (v.trim() ? '' : 'A name is required.') },
        { key: 'parent', label: 'Parent command', type: 'select', value: defaultParent?.startsWith(DEP_PREFIX) ? 'root' : defaultParent ?? 'root', options: parentOptions },
      ],
    });
    if (!answer) return null;
    const parent = answer.parent || undefined;
    const key = this.draft.addCommand(answer.name, parent);
    const origin = this.editor.positionOf(parent);
    const siblings = parent ? this.draft.childrenOf(parent).length - 1 : 0;
    const place = pos ?? (origin && { x: origin.x + CHILD_OFFSET.x, y: origin.y + siblings * CHILD_OFFSET.y });
    if (place) this.editor.place(key, place);
    this.#refreshGraph();
    this.editor.select({ type: 'node', id: key });
    return key;
  }

  /**
   * A connection was dragged from a port onto empty canvas: create what would sit at the other end.
   * subcommands/parent -> command, inherits/inherited-by -> dependency or command, arguments -> argument.
   */
  async #createFromDrop({ origin, at }) {
    const { node } = origin.ref;
    const { kind, side } = origin;
    if (kind === 'tree' && side === 'out') return this.addCommand(node, at);
    if (kind === 'tree') {
      const key = await this.addCommand(draftParentOrRoot(this.draft, node), at);
      if (key) this.draft.setParent(node, key);
      return null;
    }
    if (kind === 'inherit' && side === 'out') return this.#createDependency(node, at);
    if (kind === 'inherit') {
      const key = await this.addCommand(undefined, at);
      if (key) this.draft.addInherit(key, node.slice(DEP_PREFIX.length));
      return null;
    }
    if (kind === 'arg' && side === 'out') return this.#createArgument(node);
    return null;
  }

  async #createDependency(key, at) {
    const options = this.repositoryNames().filter((n) => !this.draft.dependencies().includes(n) && n !== this.draft.name);
    const answer = await formDialog({
      title: 'Inherit from another sigil', submitLabel: 'Add',
      fields: [{ key: 'name', label: 'Sigil', hint: 'Added to depends if it is not there yet.', ...(options.length
        ? { type: 'select', options: options.map((n) => ({ value: n, label: n })) }
        : { validate: (v) => (v.trim() ? '' : 'Required') }) }],
    });
    if (!answer) return;
    this.draft.addDependency(answer.name);
    this.draft.addInherit(key, answer.name);
    this.editor.place(DEP_PREFIX + answer.name, at);
    this.#refreshGraph();
  }

  async #createArgument(key) {
    const answer = await formDialog({
      title: 'Add argument', submitLabel: 'Add',
      fields: [{ key: 'kind', label: 'Kind', type: 'select', value: 'argument',
        options: Object.entries(ARG_KINDS).map(([value, def]) => ({ value, label: def.label })) }],
    });
    if (!answer) return;
    const def = this.draft.def(key);
    def.args = [...(Array.isArray(def.args) ? def.args : []), ARG_KINDS[answer.kind].fresh()];
    this.draft.emit('structure');
    this.editor.select({ type: 'node', id: key });
  }
}

const draftParentOrRoot = (draft, key) => draft.parentOf(key) ?? 'root';

