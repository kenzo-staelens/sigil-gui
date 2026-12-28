import { api } from '../api.js';
import { h, setChildren } from '../dom.js';
import { session } from '../session.js';
import { collectionField, usableCollections } from './collection-field.js';

/** Teams you may own sigils in: a member role that is not viewer (site admins outside a team have no my_role there). */
async function memberTeams() {
  if (!session.enabled || !session.user) return [];
  try { return (await api.teams.mine()).filter((team) => team.my_role && team.my_role !== 'viewer'); } catch { return []; }
}

/** True when an owner ({type, id}) is the given team. */
export const isTeamOwned = (owner, teamId) => owner?.type === 'team' && String(owner.id) === String(teamId);

/**
 * Owner + collection for a new sigil or a fork. Owner is Me or a team you belong to. A team owner narrows the collection
 * picker to that team's collections; picking a team collection selects its team (a sigil in a team collection is team-owned).
 * Resolves to {element, pick}: element is null with accounts off (show nothing); pick() -> {collectionId, ownerTeam}
 * or null when the collection text is not a suggestion. ownerTeam is null for Me.
 */
export async function ownerAndCollection({ idPrefix, current = null, collectionId = null, ownerTeam = null }) {
  const [teams, options] = await Promise.all([memberTeams(), usableCollections(current)]);
  const byId = (id) => options.find((o) => String(o.id) === String(id));
  const start = ownerTeam ?? (byId(collectionId)?.owner?.type === 'team' ? byId(collectionId).owner.id : null);

  const teamNote = h('div', { class: 'help' }, 'Team sigils are private to the team.');
  const owner = h('select', { id: `${idPrefix}-owner`, onchange: () => rebuild(picker.pick()?.id ?? null, picker.input.value) },
    h('option', { value: '' }, 'Me'),
    teams.map((team) => h('option', { value: team.id, selected: String(team.id) === String(start) }, team.name)));
  const slot = h('div');
  let picker = null;

  /** `text` is the collection text as typed: kept on an owner switch, so a refused text shows its message on submit. */
  function rebuild(selectedId, text) {
    const teamId = owner.value;
    teamNote.hidden = !teamId;
    const listed = teamId ? options.filter((o) => isTeamOwned(o.owner, teamId)) : options;
    picker = collectionField({ id: `${idPrefix}-collection`, options: listed, selectedId, onSelect: follow });
    if (text !== undefined) picker.input.value = text;
    setChildren(slot, picker.row);
  }

  /** The text now names a collection: its owner becomes the owner of the sigil (a team collection selects that team). */
  function follow() {
    const chosen = picker.pick();
    const found = chosen?.id != null ? byId(chosen.id) : null;
    const wanted = found?.owner?.type === 'team' ? String(found.owner.id) : '';
    if (!found || wanted === owner.value) return;
    owner.value = wanted;
    rebuild(chosen.id);
  }

  if (start !== null) owner.value = String(start);
  rebuild(collectionId); // an id outside the owner's list is shown blank by the picker

  const element = session.enabled && h('div', {},
    teams.length > 0 && h('div', { class: 'field' }, h('label', { for: `${idPrefix}-owner` }, 'Owner'), owner, teamNote),
    slot);
  return {
    element,
    pick: () => {
      const chosen = picker.pick();
      return chosen && { collectionId: chosen.id, ownerTeam: owner.value ? Number(owner.value) : null };
    },
  };
}
