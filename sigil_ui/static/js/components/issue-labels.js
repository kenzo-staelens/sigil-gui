import { h } from '../dom.js';
import { LIMITS } from '../issues-api.js';

/** "bug, ui,bug" -> ['bug', 'ui']; the first problem found is returned as `error`. */
export function parseLabels(text) {
  const labels = [...new Set(text.split(',').map((l) => l.trim()).filter(Boolean))];
  const error = labels.length > LIMITS.labels ? `Use at most ${LIMITS.labels} labels.`
    : labels.some((l) => l.length > LIMITS.label) ? `A label can have at most ${LIMITS.label} characters.` : '';
  return { labels, error };
}

const HEX = /^#[0-9a-f]{6}$/i;

/**
 * One label as a pill. colors = the issue's label_colors map. The colour reaches the CSS only as --lc,
 * and only when it is a #rrggbb value. onPick makes the pill a button (filter by this label).
 */
export function labelPill(name, colors = {}, onPick = null) {
  const colour = HEX.test(colors?.[name] ?? '') ? colors[name] : null;
  const props = { class: `label-pill${colour ? ' label-pill-coloured' : ''}`, style: colour ? `--lc:${colour}` : null };
  return onPick
    ? h('button', { type: 'button', ...props, onclick: () => onPick(name) }, name)
    : h('span', props, name);
}

/** Label pills for a list of names. */
export const labelChips = (labels, { colors, onPick } = {}) => labels.map((name) => labelPill(name, colors, onPick));

/** The two issue states (filter tabs): label, icon, the timeline phrase for a change to that state, the composer's button verb. */
export const ISSUE_STATES = {
  open: { label: 'Open', icon: 'issue-open', verb: 'reopened this', action: 'Reopen' },
  closed: { label: 'Closed', icon: 'issue-closed', verb: 'closed this', action: 'Close' },
};

/** A closed issue with resolution 'resolved' is a variant of closed with its own look (the check icon, green). */
const RESOLVED = { label: 'Resolved', icon: 'check', verb: 'closed this as resolved' };

/** The look of an issue: `key` is its CSS suffix (issue-state-<key>). */
export const issueView = (state, resolution = '') => (state === 'closed' && resolution === 'resolved'
  ? { key: 'resolved', ...RESOLVED } : { key: state, ...ISSUE_STATES[state] });

export const stateChip = (state, resolution) => {
  const view = issueView(state, resolution);
  return h('span', { class: `chip issue-state-${view.key}` }, view.label);
};
