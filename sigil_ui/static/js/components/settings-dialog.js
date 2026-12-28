import { api } from '../api.js';
import { h } from '../dom.js';
import { collectionField, usableCollections } from './collection-field.js';
import { cancelButton, confirmDialog, dialogShell, open } from './dialog.js';
import { moveOwnerDialog } from './move-owner-dialog.js';
import { session } from '../session.js';
import { toast, toastError } from './toast.js';

const VISIBILITY = [
  ['private', 'Private: only me (and admins)'],
  ['team', 'Team: its members can edit'],
  ['public', 'Global: anyone, even without signing in, read only'],
];
const TEAM_VISIBILITY = [
  ['private', 'Private: team members only'],
  ['public', 'Global: anyone, even without signing in, read only'],
];
const linkUrl = (token) => `${location.origin}/share/${token}`;
const ownerLine = (settings) => {
  if (settings.owner?.type !== 'team') return `Owner: ${settings.owner?.name ?? 'nobody (admins only)'}`;
  return settings.created_by ? `Team ${settings.owner.name} · created by ${settings.created_by}` : `Team ${settings.owner.name}`;
};

/** Settings of one sigil: collection, who can open it (with accounts on) and deletion. `collection` is {id, name, path} or null. Resolves {collection} when saved, 'deleted' after deletion, false otherwise. */
export async function settingsDialog(name, collection = null) {
  const sharing = session.enabled;
  let settings = { visibility: 'private', team_id: null, teams: [], hidden: false, link_token: null, owner: null, created_by: null };
  if (sharing) {
    try { settings = await api.sharing(name); } catch (e) { toastError(e); return false; }
  }
  const teamOwned = settings.owner?.type === 'team'; // a team-owned sigil has no team level and no team choice
  // only collections of the sigil's owner: its team's, or the owner's personal ones (the collection it has now stays listed)
  const ofOwner = (o) => (teamOwned ? o.owner?.type === 'team' && String(o.owner.id) === String(settings.owner.id)
    : o.owner?.type === 'user' && o.owner.id === settings.owner?.id);
  const options = (await usableCollections(collection)).filter((o) => !sharing || o.id === collection?.id || ofOwner(o));
  const group = collectionField({ id: 'collection', options, selectedId: collection?.id ?? null });
  const error = h('div', { class: 'error', role: 'alert' });

  const visibility = h('select', { id: 'share-vis', onchange: () => refresh() },
    (teamOwned ? TEAM_VISIBILITY : VISIBILITY).map(([value, label]) => h('option', { value, selected: value === settings.visibility }, label)));
  const team = h('select', { id: 'share-team', 'aria-label': 'Team' },
    settings.teams.map((t) => h('option', { value: t.id, selected: t.id === settings.team_id }, t.name)));
  const hidden = h('input', { type: 'checkbox', id: 'share-hidden', checked: settings.hidden });
  const linkOn = h('input', { type: 'checkbox', id: 'share-link', checked: Boolean(settings.link_token), onchange: () => refresh() });
  const linkField = h('input', { type: 'text', readOnly: true, 'aria-label': 'Share link', onfocus: (e) => e.target.select() });
  const rotate = h('input', { type: 'checkbox', id: 'share-rotate' });
  const teamRow = h('div', { class: 'field' }, h('label', { for: 'share-team' }, 'Team'),
    settings.teams.length ? team : h('span', { class: 'muted' }, 'No teams.'));
  const linkRow = h('div', { class: 'field' }, linkField,
    h('div', { class: 'list-row' },
      h('button', { type: 'button', onclick: () => navigator.clipboard?.writeText(linkField.value).then(() => toast('Link copied', 'success')) }, 'Copy link'),
      h('label', {}, rotate, ' Make a new link on save (the old one stops working)')));

  function refresh() {
    teamRow.hidden = visibility.value !== 'team';
    linkRow.hidden = !linkOn.checked;
    linkField.value = settings.link_token ? linkUrl(settings.link_token) : 'A link is created when you save.';
  }
  refresh();

  let saved = collection; // what the server has, once a step succeeded (a later refused step keeps the dialog open)
  // A move closes this dialog as 'moved': the caller reloads the sigil, since its owner (and maybe its access) changed.
  const moveOwner = async () => {
    const answer = await moveOwnerDialog(name, settings.owner);
    if (!answer) return;
    if (answer.collection_cleared) saved = null;
    dialog.close('moved');
  };
  const sharingFields = sharing && [
      h('h3', {}, 'Sharing'),
      h('p', { class: 'muted' }, ownerLine(settings), ' ',
        h('button', { type: 'button', class: 'btn-quiet', onclick: moveOwner }, 'Move…')),
      h('div', { class: 'field' }, h('label', { for: 'share-vis' }, 'Who can open it'), visibility),
      !teamOwned && teamRow,
      h('div', { class: 'field field-bool' }, hidden, h('label', { for: 'share-hidden' }, 'Hide from lists'),
        h('div', { class: 'help' }, 'Unlisted; still openable by name.')),
      h('div', { class: 'field field-bool' }, linkOn, h('label', { for: 'share-link' }, 'Anyone with the link can view'),
        h('div', { class: 'help' }, 'Read only, works without an account, and is never listed.')),
      linkRow];
  // Delete is a plain button: as a submit button placed before Save it would take Enter from any field
  const deleteButton = h('button', { type: 'button', class: 'btn-danger', onclick: () => dialog.close('delete') }, 'Delete this sigil…');
  const save = h('button', { value: 'ok', class: 'btn-primary' }, 'Save');

  const { dialog } = dialogShell({
    title: `Settings: ${name}`,
    body: h('div', { class: 'form' },
      sharing && group.row,
      error,
      sharingFields,
      h('h3', {}, 'Danger zone'),
      h('div', {}, deleteButton)),
    actions: [cancelButton(), save],
    // Nothing inside is focused on open (the collection field used to be): the container takes focus, so Esc works and no value is pre-selected.
    dialogProps: { tabindex: -1, autofocus: true },
    formProps: { onsubmit: async (event) => {
      event.preventDefault(); // stay open until the server has answered; a refusal shows here
      const picked = group.pick();
      if (!picked) { error.textContent = 'Pick a collection from the suggestions, or clear the field.'; return; }
      save.disabled = true;
      try {
        if (picked.id !== (saved?.id ?? null)) saved = (await api.setCollection(name, picked.id)).collection;
        if (sharing) {
          await api.setSharing(name, {
            visibility: visibility.value, team_id: visibility.value === 'team' ? Number(team.value) : undefined,
            hidden: hidden.checked, link: linkOn.checked, rotate: rotate.checked,
          });
        }
        toast('Saved', 'success');
        dialog.close('ok');
      } catch (e) {
        error.textContent = e.message;
        save.disabled = false;
      }
    } },
  });
  queueMicrotask(() => dialog.focus()); // after showModal() ran, which focuses the first field itself
  const result = await open(dialog);
  if (result === 'delete') return deleteSigil(name);
  if (result === 'moved') return { collection: saved, moved: true };
  if (result !== 'ok') return saved === collection ? false : { collection: saved }; // cancelled after a collection was already saved
  return { collection: saved };
}

async function deleteSigil(name) {
  const ok = await confirmDialog(`Delete "${name}" and all of its files from the repository? This cannot be undone.`,
    { title: 'Delete sigil', confirmLabel: 'Delete', danger: true });
  if (!ok) return false;
  try { await api.deleteSigil(name); toast(`Deleted ${name}`); return 'deleted'; } catch (e) { toastError(e); return false; }
}
