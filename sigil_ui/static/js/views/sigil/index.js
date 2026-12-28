import { api } from '../../api.js';
import { confirmDialog } from '../../components/dialog.js';
import { plural } from '../../components/format.js';
import { icon } from '../../components/icons.js';
import { pickFromPalette } from '../../components/palette.js';
import { exportItems } from '../../components/export-menu.js';
import { dropdown, menuItem, menuSeparator } from '../../components/menu.js';
import { forkSigil } from '../../components/fork.js';
import { settingsDialog } from '../../components/settings-dialog.js';
import { toast, toastError } from '../../components/toast.js';
import { h, setChildren } from '../../dom.js';
import { navigate } from '../../router.js';
import { getSchema } from '../../schema.js';
import { session } from '../../session.js';
import { issuesApi, issuesEnabled } from '../../issues-api.js';
import { mountIssuesTab } from '../issues-tab.js';
import { CodeTab } from './code-tab.js';
import { CommandsTab } from './commands-tab.js';
import { DiagnosticsTab } from './diagnostics-tab.js';
import { SigilDraft } from './draft.js';
import { ManifestTab } from './manifest-tab.js';
import { ScriptsTab } from './scripts-tab.js';
import { searchEntries } from './search-index.js';

const encode = (name) => encodeURIComponent(name);

class SigilEditor {
  constructor(container, schema, sigil, repositoryNames, graph, { tab, issue } = {}) {
    this.container = container;
    this.draft = new SigilDraft(sigil);
    this.access = sigil.access ?? { edit: true, manage: false };
    this.collection = sigil.collection ?? null; // {id, name, path} or null
    this.repositoryNames = repositoryNames;
    this.tabs = {
      commands: { label: 'Commands', tab: new CommandsTab(this.draft, schema, `sigil:${sigil.name}`, () => this.repositoryNames) },
      code: { label: 'Code', tab: new CodeTab(this.draft) },
      manifest: { label: 'Manifest', tab: new ManifestTab(this.draft, schema, () => this.repositoryNames, graph) },
      scripts: { label: 'Files', tab: new ScriptsTab(this.draft, schema) },
      problems: { label: 'Problems', tab: new DiagnosticsTab(this.draft, () => this.validate()) },
    };
    if (issuesEnabled(session)) this.tabs.issues = { label: 'Issues', tab: this.#issuesTab(sigil.name, Number(issue) || null) };
    this.#build();
    this.tabs.code.tab.onPending = () => this.#refreshHeader();
    this.draft.subscribe(() => this.#refreshHeader());
    this.keyHandler = (e) => this.#onKey(e);
    window.addEventListener('keydown', this.keyHandler);
    if (!this.access.edit) this.#lock();
    this.#select(tab in this.tabs ? tab : 'commands');
    this.#refreshHeader();
    if (this.tabs.issues) issuesApi.counts(sigil.name).then((c) => this.#setIssueCount(c)).catch(() => {});
  }

  /** Lazy tab: mounted on first show, so the URL is only touched while it is visible. Counts are loaded eagerly by the constructor. */
  #issuesTab(name, issue) {
    const element = h('div');
    const tab = { element, mounted: null,
      onShow: () => { tab.mounted ? tab.mounted.remirror() : (tab.mounted = mountIssuesTab(element, { sigil: name, session, issue, onCounts: (c) => this.#setIssueCount(c) })); } };
    return tab;
  }

  #setIssueCount({ open }) {
    const button = this.tabButtons[Object.keys(this.tabs).indexOf('issues')];
    setChildren(button, 'Issues', open ? h('span', { class: 'badge' }, String(open)) : '');
    button.setAttribute('aria-label', open ? `Issues, ${open} open` : 'Issues');
  }

  isDirty() { return this.draft.isDirty || this.tabs.code.tab.pending; }

  async canLeave() {
    if (!this.isDirty()) return true;
    return confirmDialog('You have unsaved changes to this sigil. Leave and discard them?',
      { title: 'Unsaved changes', confirmLabel: 'Discard changes', danger: true });
  }

  unmount() {
    window.removeEventListener('keydown', this.keyHandler);
    this.tabs.issues?.tab.mounted?.unmount();
  }

  #build() {
    const lbl = (text) => h('span', { class: 'lbl' }, text);
    const { edit, manage } = this.access;
    this.titleEl = this.#titleCrumbs();
    this.status = h('span', { class: 'chip status-chip', role: 'status' }, h('span', { class: 'status-dot', 'aria-hidden': 'true' }), h('span', { class: 'status-text' }));
    // row 1 right: history, jump search, Save. Row 2 right: Export, Fork, Settings, More.
    this.searchBtn = h('button', { type: 'button', class: 'jump-btn', title: 'Jump to… (Ctrl+K)', 'aria-label': 'Jump to a command, argument or file (Ctrl+K)',
      onclick: () => this.search() }, icon('search'), lbl('Jump to…'), h('kbd', { class: 'lbl' }, 'Ctrl+K'));
    // History only exists for editable sigils (removed, not disabled, when read only).
    this.undoBtn = h('button', { type: 'button', class: 'btn-quiet btn-icon', title: 'Undo (Ctrl+Z)', 'aria-label': 'Undo (Ctrl+Z)', onclick: () => this.draft.undo() }, icon('undo'));
    this.redoBtn = h('button', { type: 'button', class: 'btn-quiet btn-icon', title: 'Redo (Ctrl+Shift+Z)', 'aria-label': 'Redo (Ctrl+Shift+Z)', onclick: () => this.draft.redo() }, icon('redo'));
    const historyGroup = edit && h('div', { class: 'head-group' }, this.undoBtn, this.redoBtn);
    const exportMenu = dropdown({ label: 'Export', summaryContent: [icon('download'), lbl('Export'), icon('chevron-down', { size: 12 })], items: exportItems(this.draft.name) });
    const forkButton = session.can_create && h('button', { type: 'button', class: edit ? 'btn' : 'btn-primary',
      'aria-label': edit ? 'Fork' : 'Fork to edit',
      onclick: () => forkSigil(this.draft.name, this.collection) }, icon('fork'), lbl(edit ? 'Fork' : 'Fork to edit'));
    const settingsButton = manage && h('button', { type: 'button', class: 'btn', 'aria-label': 'Settings',
      onclick: () => this.#openSettings() }, icon('gear'), lbl('Settings'));
    this.saveBtn = edit && h('button', { type: 'button', class: 'btn-primary', title: 'Save (Ctrl+S)', 'aria-label': 'Save',
      onclick: () => this.save() }, icon('save'), lbl('Save'));
    // More holds only the rare ones. Dependencies is for everyone, so More always shows.
    // Dependencies navigation goes through the router, which asks canLeave() (unsaved changes) before leaving
    this.revertItem = menuItem('Revert changes', null, { onclick: () => this.discard() });
    const depsItem = menuItem('Dependencies', null, { href: `#/graph?sigil=${encode(this.draft.name)}` });
    const sections = [[edit && this.revertItem], [depsItem]].map((items) => items.filter(Boolean));
    // the lbl text is hidden at narrow widths (editor.css), so the summary is icon-only there
    const moreMenu = dropdown({ label: 'More actions', summaryContent: [icon('more'), lbl('More')], title: 'More',
      items: sections.flatMap((items, i) => (i ? [menuSeparator(), ...items] : items)) });
    this.tabButtons = Object.entries(this.tabs).map(([id, { label }]) => h('button', {
      type: 'button', role: 'tab', id: `tab-${id}`, 'aria-controls': `panel-${id}`, onclick: () => this.#select(id),
      onkeydown: (e) => this.#tabKey(e, id),
    }, label));
    this.panels = Object.entries(this.tabs).map(([id, { tab }]) =>
      h('div', { role: 'tabpanel', id: `panel-${id}`, 'aria-labelledby': `tab-${id}`, class: 'tab-panel', hidden: true }, tab.element));
    this.container.append(h('div', { class: 'full-page' },
      h('div', { class: 'sigil-head' },
        h('div', { class: 'sigil-title' },
          h('a', { href: '#/', class: 'back', 'aria-label': 'Back to sigils' }, '← ', lbl('Sigils')), this.titleEl, this.status),
        h('div', { class: 'sigil-actions' }, historyGroup, edit && h('span', { class: 'head-sep', 'aria-hidden': 'true' }),
          this.searchBtn, this.saveBtn)),
      h('div', { class: 'sigil-tabrow' },
        h('div', { class: 'tabs', role: 'tablist', 'aria-label': 'Sigil sections' }, this.tabButtons),
        h('div', { class: 'sigil-actions' }, exportMenu, forkButton, settingsButton, moreMenu)),
      h('div', { class: 'tab-panels' }, this.panels)));
  }

  /** Collection trail before the name (`Work / Ops / name`). Only the leaf collection has an id, so only it links; ancestors are plain text. */
  #titleCrumbs() {
    const name = h('h1', { title: this.draft.name }, h('span', { 'aria-current': 'page' }, this.draft.name));
    if (!this.collection) return name;
    const ancestors = this.collection.path.split(' / ').slice(0, -1);
    return h('nav', { class: 'crumbs', 'aria-label': 'Breadcrumb' },
      h('span', { class: 'crumb-collection' },
        ancestors.length > 0 && h('span', { class: 'muted' }, `${ancestors.join(' / ')} / `),
        h('a', { href: `#/search?collection=${this.collection.id}` }, this.collection.name), ' / '),
      name);
  }

  async #openSettings() {
    const result = await settingsDialog(this.draft.name, this.collection);
    if (result === 'deleted') return navigate('#/');
    if (!result) return;
    // ponytail: the router remounts only when the hash changes, so toggle one trailing '?' or '&' (the query stays). Upgrade: a real remount call if the router exports one.
    if (result.moved) {
      const clean = location.hash.replace(/[?&]+$/, '');
      addEventListener('hashchange', () => history.replaceState(null, '', clean), { once: true });
      return navigate(clean + (/[?&]$/.test(location.hash) ? '' : location.hash.includes('?') ? '&' : '?'));
    }
    this.collection = result.collection;
    const next = this.#titleCrumbs();
    this.titleEl.replaceWith(next);
    this.titleEl = next;
  }

  /** Throw away every unsaved change, after asking. */
  async discard() {
    if (!this.isDirty()) return;
    const ok = await confirmDialog('Go back to the last saved version of this sigil? Your unsaved changes will be lost.',
      { title: 'Discard changes', confirmLabel: 'Discard changes', danger: true });
    if (ok) this.draft.revert();
  }

  /** Read only: nothing in the panels may change the draft. Controls are disabled as they appear. */
  #lock() {
    const keep = '.issues-panel *, .ne-controls *, .ne-toggle *, .script-item, .arg-toggle, .ne-viewport *';
    const lockAll = () => this.container.querySelectorAll('.tab-panels input, .tab-panels select, .tab-panels textarea, .tab-panels button')
      .forEach((el) => {
        if (el.matches(keep)) return;
        if (el.matches('textarea, input[type=text], input:not([type])')) el.readOnly = true; else el.disabled = true;
      });
    new MutationObserver(lockAll).observe(this.container.querySelector('.tab-panels'), { childList: true, subtree: true });
    this.tabs.commands.tab.editor.readOnly = true;
    lockAll();
  }

  #tabKey(event, id) {
    const ids = Object.keys(this.tabs);
    const delta = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!delta) return;
    const next = ids[(ids.indexOf(id) + delta + ids.length) % ids.length];
    this.#select(next);
    this.tabButtons[ids.indexOf(next)].focus();
  }

  #select(id) {
    const ids = Object.keys(this.tabs);
    this.tabButtons.forEach((b, i) => {
      const active = ids[i] === id;
      b.setAttribute('aria-selected', String(active));
      b.tabIndex = active ? 0 : -1;
      this.panels[i].hidden = !active;
    });
    this.tabs[id].tab.onShow?.();
    if (id !== 'issues' && location.hash.includes('tab=issues')) history.replaceState(null, '', `#/sigil/${encode(this.draft.name)}`); // no stale deep link, no remount
  }

  #refreshHeader() {
    const dirty = this.isDirty();
    const { edit } = this.access;
    const text = !edit ? 'Read only' : dirty ? 'Unsaved changes' : 'Saved';
    this.status.querySelector('.status-text').textContent = text;
    this.status.title = !edit ? 'You can view this sigil but not change it' : text;
    this.status.classList.toggle('chip-warn', dirty && edit);
    this.status.classList.toggle('chip-ok', edit && !dirty);
    if (edit) {
      this.saveBtn.disabled = !dirty; // visible but inert when clean: no layout jump when it appears
      this.undoBtn.disabled = !this.draft.canUndo;
      this.redoBtn.disabled = !this.draft.canRedo;
    }
    this.revertItem.disabled = !dirty;
    const problems = this.draft.diagnostics;
    const errors = problems.filter((d) => d.level === 'error').length;
    const problemsTab = this.tabButtons[Object.keys(this.tabs).indexOf('problems')];
    setChildren(problemsTab, 'Problems', problems.length ? h('span', { class: errors ? 'badge badge-error' : 'badge' }, String(problems.length)) : '');
    problemsTab.setAttribute('aria-label', problems.length ? `Problems, ${problems.length} found${errors ? `, ${errors} errors` : ''}` : 'Problems');
    problemsTab.classList.toggle('has-errors', errors > 0);
  }

  #onKey(event) {
    if (!(event.ctrlKey || event.metaKey) || event.target.closest?.('.issues-panel')) return; // issue text fields keep the browser's own shortcuts
    const key = event.key.toLowerCase();
    if (key === 's') {
      event.preventDefault();
      if (this.isDirty() && this.access.edit) this.save();
    } else if (key === 'k') {
      event.preventDefault();
      this.search();
    } else if ((key === 'z' || key === 'y') && !event.target.closest?.('input, textarea, select, [contenteditable]')) {
      // inside a text field the browser's own undo handles typing
      event.preventDefault();
      if (!this.access.edit) return;
      if (key === 'y' || event.shiftKey) this.draft.redo(); else this.draft.undo();
    }
  }

  async search() {
    if (!(await this.tabs.code.tab.flush())) return this.#select('code');
    const entry = await pickFromPalette(searchEntries(this.draft), { placeholder: 'Find a command, argument or file…' });
    if (entry) this.reveal(entry.target);
  }

  reveal({ type, key, path }) {
    if (type === 'file') {
      this.#select('scripts');
      return this.tabs.scripts.tab.show(path);
    }
    this.#select('commands');
    this.tabs.commands.tab.reveal(key, type === 'argument' ? path : undefined);
  }

  async validate() {
    if (!(await this.tabs.code.tab.flush())) return this.#select('code');
    try {
      this.draft.setDiagnostics(await api.validate(this.draft.name, this.draft.view));
      const n = this.draft.diagnostics.length;
      toast(n ? `${plural(n, 'problem')} found` : 'No problems found', n ? 'info' : 'success');
    } catch (e) { toastError(e); }
  }

  async save() {
    if (!(await this.tabs.code.tab.flush())) return this.#select('code');
    this.saveBtn.disabled = true;
    try {
      const { view, diagnostics } = await api.saveSigil(this.draft.name, this.draft.view, this.draft.revision);
      if (view.name !== this.draft.name) {
        toast(`Saved. The sigil is now called ${view.name}.`, 'success');
        this.draft.reset(view);
        history.replaceState(null, '', `#/sigil/${encode(view.name)}`);
        return navigate(`#/sigil/${encode(view.name)}`);
      }
      this.draft.reset(view);
      this.draft.setDiagnostics(diagnostics);
      toast(diagnostics.some((d) => d.level === 'error') ? 'Saved, but there are errors' : 'Saved', 'success');
    } catch (e) { toastError(e); } finally { this.#refreshHeader(); }
  }
}

export async function mount(container, { name, query = {} }) {
  const [schema, sigil, listing, graph] = await Promise.all([getSchema(), api.getSigil(name), api.listSigils(),
    api.graph(name).catch(() => null)]).catch((e) => {
    container.append(h('div', { class: 'page' }, h('div', { class: 'banner banner-error' }, e.message), h('a', { href: '#/' }, '← Back to the repository')));
    return [];
  });
  if (!sigil) return {};
  const editor = new SigilEditor(container, schema, sigil, listing.map((s) => s.name), graph, query);
  return { unmount: () => editor.unmount(), canLeave: () => editor.canLeave(), isDirty: () => editor.isDirty() };
}
