import { renderForm } from '../../components/form.js';
import { h, setChildren } from '../../dom.js';
import { usedBy } from '../graph-focus.js';

const link = (name) => h('a', { href: `#/sigil/${encodeURIComponent(name)}` }, name);
/** Names joined by ", " (render maps one name to a node or text). */
const joined = (names, render) => names.flatMap((n, i) => [i ? ', ' : '', render(n)]);

/** Manifest fields; `depends` is edited here and shown as ghost nodes on the commands tab. */
export class ManifestTab {
  constructor(draft, schema, repositoryNames, graph) {
    this.graph = graph; // /api/graph payload or null when it could not be loaded
    this.draft = draft;
    this.schema = schema;
    this.repositoryNames = repositoryNames;
    this.element = h('section', { class: 'page narrow' });
    this.relations = h('p', { class: 'muted relations' });
    draft.subscribe((kind) => { if (kind === 'reset') this.render(); else this.#renderRelations(); });
    this.render();
  }

  onShow() { this.render(); }

  /** "Depends on 2: a, b · Used by 1: c" (lists only when non-empty; "Depends on 0 · Used by 0" when empty). */
  #renderRelations() {
    const known = new Set(this.repositoryNames());
    const deps = this.draft.dependencies();
    const users = this.graph ? usedBy(this.graph, this.draft.name) : null;
    setChildren(this.relations,
      `Depends on ${deps.length}`, deps.length ? [': ', joined(deps, (n) => (known.has(n) ? link(n) : `${n} (missing)`))] : '',
      users && ' · ', users && `Used by ${users.length}`, users?.length ? [': ', joined(users, link)] : '',
      ' · ', h('a', { href: `#/graph?sigil=${encodeURIComponent(this.draft.name)}` }, 'Open graph'));
  }

  render() {
    this.#renderRelations();
    const ctx = { options: { repository: this.repositoryNames() } };
    this.element.replaceChildren(
      h('h2', {}, 'Manifest'),
      h('p', { class: 'muted' }, 'At runtime only include and depends are read.'),
      this.relations,
      renderForm({
        fields: this.schema.manifest, data: this.draft.manifest, ctx, mono: ['name', 'version'],
        onChange: (key) => this.draft.emit(key === 'depends' ? 'manifest' : 'content'),
      }));
  }
}
