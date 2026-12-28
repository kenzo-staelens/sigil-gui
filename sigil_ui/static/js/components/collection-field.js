import { api } from '../api.js';
import { h } from '../dom.js';
import { session } from '../session.js';
import { suggestInput } from './suggest-input.js';

const MAX_SUGGESTIONS = 30;

/** "Work / Ops": the path of a collection, walking parent_id through the same list. */
export function pathOf(item, items) {
  const byId = new Map(items.map((i) => [i.id, i]));
  const names = [];
  for (let node = item; node; node = byId.get(node.parent_id)) names.unshift(node.name);
  return names.join(' / ');
}

/**
 * Collections the viewer may put sigils into, as [{id, path}]. `current` ({id, path}, the collection a sigil already has)
 * is kept even when it is not listed for this viewer, so the field can show it. Accounts off or unreachable: none.
 */
export async function usableCollections(current = null) {
  let items = [];
  if (session.enabled) {
    try { items = (await api.collections.list({ limit: 200 })).items; } catch { /* no suggestions */ }
  }
  const options = items.filter((c) => c.can_use).map((c) => ({ id: c.id, path: pathOf(c, items), owner: c.owner }));
  if (current && !options.some((o) => o.id === current.id)) options.push(current);
  return options;
}

/**
 * Collection picker: a text box that suggests collection paths. pick() -> {id} (id is null when blank),
 * or null when the text is not one of the options (the caller shows the error). set(id) fills the text from an id.
 * onSelect() runs after a suggestion is chosen or the typed text is committed (blur), so a caller can follow the choice.
 */
export function collectionField({ id, options, selectedId = null, label = 'Collection', placeholder = 'No collection', onSelect }) {
  const idByPath = new Map(options.map((o) => [o.path.toLowerCase(), o.id]));
  const pathById = new Map(options.map((o) => [o.id, o.path]));
  const numeric = (value) => (value === null || value === undefined || value === '' ? null : Number(value)); // ids arrive as strings from the URL
  const suggest = suggestInput({ id, value: pathById.get(numeric(selectedId)) ?? '', placeholder, label,
    lookup: (text) => options.map((o) => o.path).filter((p) => p.toLowerCase().includes(text.toLowerCase())).slice(0, MAX_SUGGESTIONS),
    onPick: () => onSelect?.() });
  suggest.input.addEventListener('change', () => onSelect?.());
  const pick = () => {
    const text = suggest.input.value.trim();
    if (!text) return { id: null };
    const found = idByPath.get(text.toLowerCase());
    return found === undefined ? null : { id: found };
  };
  return {
    input: suggest.input,
    element: suggest.element,
    pick,
    set: (collectionId) => { suggest.input.value = pathById.get(numeric(collectionId)) ?? ''; },
    row: h('div', { class: 'field' }, h('label', { for: id }, label), suggest.element),
  };
}
