import { api } from '../api.js';
import { cancelButton, open } from '../components/dialog.js';
import { ownerAndCollection } from '../components/owner-field.js';
import { toast, toastError } from '../components/toast.js';
import { h } from '../dom.js';
import { VISIBILITY_LABEL } from '../visibility.js';
import { preferences } from '../preferences.js';
import { navigate } from '../router.js';
import { session } from '../session.js';

const NAME_RE = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$/;

/** A personal sigil starts private; apply the account's default level. Failing (no teams, no right) only warns: the sigil exists. Team-owned sigils stay private. */
async function applyDefaultVisibility(name) {
  const level = preferences.default_visibility;
  if (!session.enabled || level === 'private') return;
  try {
    const settings = level === 'team' ? { visibility: 'team', team_id: (await api.sharing(name)).teams?.[0]?.id } : { visibility: level };
    if (level === 'team' && settings.team_id == null) throw new Error('you are not in a team yet');
    await api.setSharing(name, settings);
  } catch (e) {
    toast(`Created, but could not make it ${VISIBILITY_LABEL[level]}: ${e.message}. It stays private.`, 'error');
  }
}

/**
 * Ask for a name, owner (Me or a team) and collection, create the sigil, open it. Shared by every "New sigil" button.
 * `collectionId` wins over the account default; `ownerTeam` preselects a team (the team page's "New sigil").
 */
export async function createSigilFlow(suggestion = '', collectionId = null, ownerTeam = null) {
  const nameInput = h('input', { id: 'new-name', type: 'text', value: suggestion, autocomplete: 'off' });
  const error = h('div', { class: 'error' });
  const target = await ownerAndCollection({ idPrefix: 'new', ownerTeam,
    collectionId: collectionId ?? preferences.default_collection_id });
  const form = h('form', { method: 'dialog' }, h('h2', {}, 'New sigil'),
    h('div', { class: 'field' }, h('label', { for: 'new-name' }, 'Name'), nameInput,
      h('div', { class: 'help' }, 'Also the root command name.'), error),
    target.element,
    h('div', { class: 'dialog-actions' }, cancelButton(),
      h('button', { value: 'ok', class: 'btn-primary' }, 'Create')));
  form.addEventListener('submit', (event) => {
    if (event.submitter?.value !== 'ok') return;
    if (!NAME_RE.test(nameInput.value.trim())) error.textContent = 'Use letters, digits, "_", "-" or "." (max 64).';
    else if (!target.pick()) error.textContent = 'Pick a collection from the suggestions, or clear the field.';
    else return;
    event.preventDefault();
  });
  const dialog = h('dialog', {}, form);
  queueMicrotask(() => nameInput.focus());
  if ((await open(dialog)) !== 'ok') return null;
  const { collectionId: pickedCollection, ownerTeam: pickedTeam } = target.pick();
  try {
    const created = await api.createSigil(nameInput.value.trim(), pickedCollection, pickedTeam);
    if (!pickedTeam) await applyDefaultVisibility(created.name);
    toast(`Created ${created.name}`, 'success');
    navigate(`#/sigil/${encodeURIComponent(created.name)}`);
    return created;
  } catch (e) {
    toastError(e);
    return null;
  }
}
