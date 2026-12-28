/** Words for a sigil's sharing level, shared by every list that shows it. */
export const VISIBILITY_LABEL = { private: 'Private', team: 'Team', public: 'Global' };
const VISIBILITY_TONE = { private: 'chip-private', team: 'chip-team', public: 'chip-public' };

/**
 * Chip {label, tone, title?} for a sigil's access payload. A team-owned private sigil reads as its team (team tone,
 * title says who can see it); Global is always Global. Personal and legacy levels keep the plain words.
 */
export function visibilityChip(access) {
  if (access.owner_team && access.visibility === 'private') {
    return { label: access.owner_team.name, tone: 'chip-team', title: `Private to team ${access.owner_team.name}` };
  }
  return { label: VISIBILITY_LABEL[access.visibility] ?? access.visibility, tone: VISIBILITY_TONE[access.visibility] ?? '' };
}
