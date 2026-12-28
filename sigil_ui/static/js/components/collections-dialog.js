import { api } from '../api.js';
import { h, setChildren } from '../dom.js';
import { session } from '../session.js';
import { collectionField, pathOf } from './collection-field.js';
import { cancelButton, confirmDialog, open } from './dialog.js';
import { renderCollections } from './collection-tree.js';
import { plural } from './format.js';
import { icon } from './icons.js';
import { toast, toastError } from './toast.js';

const MAX_DEPTH = 5; // root = 1, same limit as the server
const MAX_NAME = 60;
const MAX_DESCRIPTION = 500;
const keyOf = (owner) => `${owner.type}:${owner.id}`;
const ownerLabel = (owner) => (owner.type === 'user' && owner.id === session.user ? 'Me' : owner.name);
const field = (label, control) => h('div', { class: 'field' }, h('label', { for: control.id }, label), control);

/**
 * Manage collections: browse the tree (every collection the viewer can list), edit the selected one when it is theirs to manage,
 * create top-level or sub-collections, delete. Only the server decides what is allowed; the buttons here follow can_manage.
 */
class CollectionManager {
  constructor() {
    this.items = [];
    this.selectedId = null;
    this.creating = false;
    this.teams = []; // teams the viewer owns or administers: possible owners of a top-level collection
    this.browse = h('div', { class: 'coll-browse' });
    this.detail = h('div', { class: 'coll-detail' });
    this.dialog = h('dialog', { class: 'coll-dialog', 'aria-labelledby': 'coll-dialog-title' },
      h('h2', { id: 'coll-dialog-title' }, 'Collections'),
      h('div', { class: 'coll-layout' }, this.browse, this.detail),
      h('div', { class: 'dialog-actions' }, cancelButton('Close')));
  }

  get selected() { return this.items.find((item) => item.id === this.selectedId) ?? null; }

  /** Resolves false when the list could not be loaded (the dialog is then not shown). */
  async load(selectId) {
    try { this.items = (await api.collections.list({ limit: 200 })).items; } catch (e) { toastError(e); return false; }
    this.selectedId = selectId ?? this.items[0]?.id ?? null; // nothing chosen: the first collection
    this.creating = false;
    if (this.items.length) this.render();
    else await this.startCreating(false);
    return true;
  }

  /** A top-level collection (parentChosen false) or a sub-collection of the selected one. */
  async startCreating(parentChosen) {
    this.creating = true;
    if (!parentChosen) {
      this.selectedId = null;
      this.teams = await this.manageableTeams();
    }
    this.render();
  }

  async manageableTeams() {
    try {
      return (await api.teams.search({ per_page: 100 })).items.filter((team) => team.my_role === 'owner' || team.my_role === 'admin');
    } catch {
      return [];
    }
  }

  render() {
    setChildren(this.browse,
      h('div', { class: 'coll-browse-head' }, h('button', { type: 'button', class: 'btn', onclick: () => this.startCreating(false) }, icon('plus'), 'New collection')),
      this.items.length
        ? renderCollections(this.items, { selectedId: this.selectedId, renderItem: (node, { selected }) => this.browseItem(node, selected) })
        : h('p', { class: 'muted' }, 'No collections yet.'));
    const node = this.creating ? null : this.selected;
    setChildren(this.detail, this.creating ? this.newForm() : node && this.existing(node));
    if (this.creating) this.detail.querySelector('#coll-name').focus();
  }

  browseItem(node, selected) {
    return h('button', { type: 'button', class: 'facet', 'aria-current': selected ? 'true' : false,
      onclick: () => { this.selectedId = node.id; this.creating = false; this.render(); } },
    h('span', {}, node.name), h('span', { class: 'chip' }, node.subtree_count));
  }

  facts(node) {
    const subs = this.items.filter((item) => item.parent_id === node.id).length;
    return h('p', { class: 'muted' }, `Owner: ${ownerLabel(node.owner)} · ${plural(node.sigil_count, 'sigil')} · ${plural(subs, 'sub-collection')}`);
  }

  existing(node) {
    if (!node.can_manage) {
      return h('div', { class: 'coll-summary' }, h('h3', {}, node.name), node.description && h('p', {}, node.description), this.facts(node));
    }
    const name = h('input', { id: 'coll-name', type: 'text', maxLength: MAX_NAME, value: node.name, autocomplete: 'off' });
    const description = h('input', { id: 'coll-description', type: 'text', maxLength: MAX_DESCRIPTION, value: node.description, autocomplete: 'off' });
    const parent = collectionField({ id: 'coll-parent', label: 'Parent collection', placeholder: 'Top level',
      options: this.parentOptions(node), selectedId: node.parent_id });
    const error = h('div', { class: 'error', role: 'alert' });
    return h('form', { class: 'coll-form', onsubmit: (event) => { event.preventDefault(); this.save(node, { name, description, parent }, error); } },
      h('div', { class: 'form' }, field('Name', name), field('Description', description), parent.row, this.facts(node)),
      error,
      h('div', { class: 'dialog-actions' },
        h('button', { type: 'button', class: 'btn-danger coll-delete', onclick: () => this.remove(node) }, icon('trash'), 'Delete'),
        node.depth < MAX_DEPTH && h('button', { type: 'button', onclick: () => this.startCreating(true) }, icon('plus'), 'New sub-collection'),
        h('button', { type: 'submit', class: 'btn-primary' }, 'Save')));
  }

  /** Where a collection may move: the same owner, and not itself or anything inside it. Top level is the blank text. */
  parentOptions(node) {
    const byId = new Map(this.items.map((item) => [item.id, item]));
    const inside = (item) => {
      for (let c = item; c; c = byId.get(c.parent_id)) if (c.id === node.id) return true;
      return false;
    };
    return this.items.filter((item) => keyOf(item.owner) === keyOf(node.owner) && !inside(item))
      .map((item) => ({ id: item.id, path: pathOf(item, this.items) }));
  }

  newForm() {
    const parent = this.selected; // set when a sub-collection is started from its row
    const name = h('input', { id: 'coll-name', type: 'text', maxLength: MAX_NAME, autocomplete: 'off', autofocus: true });
    const description = h('input', { id: 'coll-description', type: 'text', maxLength: MAX_DESCRIPTION, autocomplete: 'off' });
    const owner = h('select', { id: 'coll-owner' }, h('option', { value: '' }, 'Me'),
      this.teams.map((team) => h('option', { value: team.id }, team.name)));
    const error = h('div', { class: 'error', role: 'alert' });
    return h('form', { class: 'coll-form', onsubmit: (event) => {
      event.preventDefault();
      this.create(parent, { name: name.value.trim(), description: description.value.trim(), owner: owner.value }, error);
    } },
    h('h3', {}, parent ? `New sub-collection in ${parent.name}` : 'New collection'),
    h('div', { class: 'form' }, field('Name', name), field('Description', description),
      parent ? h('p', { class: 'muted' }, `Owner: ${ownerLabel(parent.owner)}`) : field('Owner', owner)),
    error,
    h('div', { class: 'dialog-actions' }, h('button', { type: 'submit', class: 'btn-primary' }, 'Create')));
  }

  async create(parent, { name, description, owner }, error) {
    error.textContent = '';
    if (!name) { error.textContent = 'Give the collection a name.'; return; }
    const body = { name, description };
    if (parent) body.parent_id = parent.id;
    else if (owner) body.owner_team = Number(owner);
    try {
      const created = await api.collections.create(body);
      toast(`Created ${created.name}`, 'success');
      await this.load(created.id);
    } catch (e) { error.textContent = e.message; }
  }

  async save(node, { name, description, parent }, error) {
    error.textContent = '';
    const nameText = name.value.trim();
    const picked = parent.pick();
    if (!nameText) error.textContent = 'Give the collection a name.';
    else if (!picked) error.textContent = 'Pick a collection from the suggestions, or clear the field.';
    if (error.textContent) return;
    const changes = {};
    if (nameText !== node.name) changes.name = nameText;
    if (description.value.trim() !== node.description) changes.description = description.value.trim();
    if (picked.id !== (node.parent_id ?? null)) changes.parent_id = picked.id;
    if (!Object.keys(changes).length) return;
    try {
      await api.collections.patch(node.id, changes);
      toast('Saved', 'success');
      await this.load(node.id);
    } catch (e) { error.textContent = e.message; }
  }

  async remove(node) {
    const sure = await confirmDialog('Sigils inside stay in the repository and only leave the collection.',
      { title: `Delete "${node.name}"?`, confirmLabel: 'Delete', danger: true });
    if (!sure) return;
    try {
      await api.collections.remove(node.id);
    } catch (e) {
      if (e.status !== 409) { toastError(e); return; }
      const inside = [e.body.children && plural(e.body.children, 'sub-collection'), e.body.sigils && plural(e.body.sigils, 'sigil')].filter(Boolean);
      const all = await confirmDialog(`${inside.join(' and ')} inside. Deleting removes them too; the sigils are kept and leave their collection.`,
        { title: 'Delete everything inside?', confirmLabel: 'Delete all', danger: true });
      if (!all) return;
      try { await api.collections.remove(node.id, true); } catch (err) { toastError(err); return; }
    }
    toast(`Deleted ${node.name}`);
    await this.load(null);
  }
}

/** Manage collections in a dialog. Resolves when it is closed; the caller refreshes whatever shows them. */
export async function collectionsDialog() {
  const manager = new CollectionManager();
  if (!await manager.load(null)) return; // blank panes are worse than the toast
  await open(manager.dialog);
}
