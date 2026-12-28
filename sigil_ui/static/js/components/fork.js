import { api } from '../api.js';
import { cancelButton, open } from './dialog.js';
import { ownerAndCollection } from './owner-field.js';
import { toast, toastError } from './toast.js';
import { h } from '../dom.js';
import { navigate } from '../router.js';

const NAME_RE = /^[A-Za-z0-9][A-Za-z0-9_.-]*$/;

/** Copy a sigil under a new name (private; owned by you or a team you belong to, in the collection you pick) and open the copy. `collection` is the source's {id, path} or null. */
export async function forkSigil(name, collection = null) {
  const nameInput = h('input', { id: 'fork-name', type: 'text', value: `${name}_fork`, autocomplete: 'off' });
  const error = h('div', { class: 'error' });
  const target = await ownerAndCollection({ idPrefix: 'fork', current: collection, collectionId: collection?.id ?? null });
  const form = h('form', { method: 'dialog' }, h('h2', {}, `Fork "${name}"`),
    h('div', { class: 'field' }, h('label', { for: 'fork-name' }, 'Name of the copy'), nameInput, error),
    target.element,
    h('div', { class: 'dialog-actions' }, cancelButton(),
      h('button', { value: 'ok', class: 'btn-primary' }, 'Fork')));
  form.addEventListener('submit', (event) => {
    if (event.submitter?.value !== 'ok') return;
    if (!NAME_RE.test(nameInput.value.trim())) error.textContent = 'Letters, digits, _ - .';
    else if (!target.pick()) error.textContent = 'Pick a collection from the suggestions, or clear the field.';
    else return;
    event.preventDefault();
  });
  const dialog = h('dialog', {}, form);
  queueMicrotask(() => nameInput.select());
  if ((await open(dialog)) !== 'ok') return;
  const { collectionId, ownerTeam } = target.pick();
  try {
    const forked = await api.forkSigil(name, nameInput.value.trim(), collectionId, ownerTeam);
    toast(`Forked as ${forked.name}`, 'success');
    navigate(`#/sigil/${encodeURIComponent(forked.name)}`);
  } catch (e) { toastError(e); }
}
