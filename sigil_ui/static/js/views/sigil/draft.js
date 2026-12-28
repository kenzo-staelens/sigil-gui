const HELPER_MARKER = '# sigil-ui: helper';
const HELPER_RE = /^#\s*sigil-ui:\s*helper\s*$/;
const MARKER_SCAN_LINES = 5; // same rule as sigil_ui/model/scripts.py
const COALESCE_MS = 800;
const MAX_HISTORY = 100;
const clone = (value) => structuredClone(value);
const dependencyName = (entry) => (typeof entry === 'string' ? entry : entry?.name);

/**
 * The working copy of one sigil. Views edit `draft.view` in place and then announce what kind of
 * change it was, so each part of the UI can refresh only what it needs:
 *   'structure'  commands or edges added/removed/reconnected
 *   'content'    a property of one command changed
 *   'manifest'   manifest changed (dependencies feed the graph)
 *   'scripts'    script files changed
 *   'reset'      draft replaced (load, save, revert)
 *   'diagnostics'
 */
export class SigilDraft {
  constructor(sigil) {
    this.listeners = new Set();
    this.diagnostics = [];
    this.diagnosticsStale = false;
    this.reset(sigil);
  }

  reset(sigil) {
    this.name = sigil.name;
    this.revision = sigil.revision;
    this.view = clone({ manifest: sigil.manifest, commands: sigil.commands, scripts: sigil.scripts });
    this.snapshot = JSON.stringify(this.view);
    this.#forgetHistory();
    this.emit('reset');
  }

  revert() {
    this.view = JSON.parse(this.snapshot);
    this.#forgetHistory();
    this.emit('reset');
  }

  // ---- undo / redo --------------------------------------------------------
  // Every change is announced through emit(); the state before it is what undo returns to.
  // Bursts of typing (same kind within COALESCE_MS) collapse into one step.
  #forgetHistory() {
    this.undoStack = [];
    this.redoStack = [];
    this.current = JSON.stringify(this.view);
    this.lastKind = null;
    this.lastAt = 0;
  }

  #record(kind) {
    const after = JSON.stringify(this.view);
    if (after === this.current) return;
    const typing = kind === 'content' || kind === 'scripts';
    const burst = typing && kind === this.lastKind && Date.now() - this.lastAt < COALESCE_MS;
    if (!burst) this.undoStack.push(this.current);
    if (this.undoStack.length > MAX_HISTORY) this.undoStack.shift();
    this.redoStack = [];
    this.current = after;
    this.lastKind = kind;
    this.lastAt = Date.now();
  }

  get canUndo() { return this.undoStack.length > 0; }
  get canRedo() { return this.redoStack.length > 0; }

  #travel(from, to) {
    if (!from.length) return;
    to.push(this.current);
    this.current = from.pop();
    this.view = JSON.parse(this.current);
    this.lastKind = null;
    this.emit('reset');
  }

  undo() { this.#travel(this.undoStack, this.redoStack); }
  redo() { this.#travel(this.redoStack, this.undoStack); }

  get isDirty() { return JSON.stringify(this.view) !== this.snapshot; }
  get commands() { return this.view.commands; }
  get manifest() { return this.view.manifest; }
  get scripts() { return this.view.scripts; }

  subscribe(listener) {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  emit(kind) {
    if (kind !== 'reset' && kind !== 'diagnostics') {
      this.diagnosticsStale = true;
      this.#record(kind);
    }
    this.listeners.forEach((fn) => fn(kind));
  }

  setDiagnostics(list) {
    this.diagnostics = list;
    this.diagnosticsStale = false;
    this.emit('diagnostics');
  }

  // ---- commands ----------------------------------------------------------
  def(key) { return this.commands[key]?.def; }
  nameOf(key) { return this.def(key)?.name ?? key; }
  parentOf(key) { return this.def(key)?.parent; }
  childrenOf(key) { return Object.keys(this.commands).filter((k) => this.parentOf(k) === key); }

  isDescendant(key, ancestor) {
    const seen = new Set();
    for (let cur = this.parentOf(key); cur && !seen.has(cur); cur = this.parentOf(cur)) {
      if (cur === ancestor) return true;
      seen.add(cur);
    }
    return false;
  }

  uniqueKey(base) {
    const slug = base.replace(/[^A-Za-z0-9_-]+/g, '_').replace(/^[^A-Za-z_]+/, '') || 'command';
    let key = slug;
    for (let n = 2; key in this.commands; n += 1) key = `${slug}_${n}`;
    return key;
  }

  addCommand(name, parent) {
    const key = this.uniqueKey(parent ? `${parent}_${name}` : name);
    this.commands[key] = { file: null, def: { name, ...(parent ? { parent } : {}), args: [] } };
    this.emit('structure');
    return key;
  }

  subtreeKeys(key) {
    return [key, ...this.childrenOf(key).flatMap((child) => this.subtreeKeys(child))];
  }

  deleteSubtree(key) {
    this.subtreeKeys(key).forEach((k) => delete this.commands[k]);
    this.emit('structure');
  }

  setParent(key, parent) {
    if (parent === undefined) delete this.def(key).parent;
    else this.def(key).parent = parent;
    this.emit('structure');
  }

  /** Replace manifest and command definitions (code view); commands keep the file they came from. */
  applyCode({ manifest, commands }) {
    this.view.manifest = manifest;
    this.view.commands = Object.fromEntries(Object.entries(commands)
      .map(([key, def]) => [key, { file: this.commands[key]?.file ?? null, def }]));
    this.emit('structure');
    this.emit('manifest');
  }

  removeArg(key, index) {
    this.def(key).args.splice(index, 1);
    this.emit('structure');
  }

  // ---- dependencies -------------------------------------------------------
  dependencies() { return (this.manifest.depends ?? []).map(dependencyName).filter(Boolean); }

  addDependency(name) {
    if (this.dependencies().includes(name)) return;
    this.manifest.depends = [...(this.manifest.depends ?? []), name];
    this.emit('manifest');
  }

  removeDependency(name) {
    this.manifest.depends = (this.manifest.depends ?? []).filter((d) => dependencyName(d) !== name);
    for (const { def } of Object.values(this.commands)) {
      if (def.inherit) def.inherit = def.inherit.filter((n) => n !== name);
      if (def.inherit?.length === 0) delete def.inherit;
    }
    this.emit('structure');
  }

  addInherit(key, name) {
    const def = this.def(key);
    def.inherit = [...new Set([...(def.inherit ?? []), name])];
    this.emit('structure');
  }

  removeInherit(key, name) {
    const def = this.def(key);
    def.inherit = (def.inherit ?? []).filter((n) => n !== name);
    if (!def.inherit.length) delete def.inherit;
    this.emit('structure');
  }

  // ---- scripts -------------------------------------------------------------
  /** Helpers are imported by other scripts, never a command's `script`; marked by a comment in the file. */
  isHelper(path) {
    return (this.scripts[path] ?? '').split('\n').slice(0, MARKER_SCAN_LINES).some((l) => HELPER_RE.test(l.trim()));
  }

  setHelper(path, on) {
    const lines = this.scripts[path].split('\n');
    const kept = lines.filter((l, i) => !(i < MARKER_SCAN_LINES && HELPER_RE.test(l.trim())));
    this.setScript(path, on ? [HELPER_MARKER, ...kept].join('\n') : kept.join('\n'));
  }

  scriptModules() {
    return [...new Set(Object.keys(this.scripts).filter((p) => p.endsWith('.py') && !this.isHelper(p)).map((p) => p.split('/').pop().replace(/\.py$/, '')))].sort();
  }

  /** script_dir of the closest ancestor (or the command itself) that sets one. */
  scriptDirOf(key) {
    const seen = new Set();
    for (let cur = key; cur && !seen.has(cur); cur = this.parentOf(cur)) {
      seen.add(cur);
      if (this.def(cur)?.script_dir) return this.def(cur).script_dir;
    }
    return undefined;
  }

  scriptPathOf(key) {
    const script = this.def(key)?.script;
    const dir = this.scriptDirOf(key);
    return script && dir ? `${dir.replace(/\/$/, '')}/${script}.py` : undefined;
  }

  setScript(path, text) {
    this.scripts[path] = text;
    this.emit('scripts');
  }

  deleteScript(path) {
    delete this.scripts[path];
    this.emit('scripts');
  }
}
