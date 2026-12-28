import { api } from '../api.js';
import { h } from '../dom.js';
import { issueHref } from '../issues-api.js';
import { preferences } from '../preferences.js';
import { session } from '../session.js';
import { visibilityChip } from '../visibility.js';
import { forkSigil } from './fork.js';
import { icon } from './icons.js';
import { plural, when } from './format.js';
import { settingsDialog } from './settings-dialog.js';

export const PER_PAGE = 20;
export const UNCOLLECTED = '__none__'; // the "no collection" value in the search API
const MAX_DEPENDENCIES_SHOWN = 3;
const href = (name) => `#/sigil/${encodeURIComponent(name)}`;

// owner and "you" stay neutral; the sharing chip (tone and label) comes from visibilityChip
function badges(sigil) {
  const { access } = sigil;
  if (!session.enabled || !access) return [];
  const chip = visibilityChip(access);
  const owner = access.owner_team ? `Team ${access.owner_team.name}` : access.owner ? `Owner: ${access.owner}` : 'No owner';
  return [
    h('span', { class: `chip ${chip.tone}`, title: chip.title ?? owner }, chip.label),
    access.hidden && h('span', { class: 'chip chip-warn', title: 'Not listed for others' }, 'Hidden'),
    access.shared_by_link && h('span', { class: 'chip', title: 'Anyone with the link can view' }, 'Link'),
  ];
}

function dependencies(sigil) {
  if (!sigil.depends.length) return null;
  const shown = sigil.depends.slice(0, MAX_DEPENDENCIES_SHOWN);
  const more = sigil.depends.length - shown.length;
  return h('span', {}, 'Depends on ', shown.map((dep) => sigil.missing?.includes(dep)
    ? h('span', { class: 'chip chip-warn', }, `${dep} (missing)`)
    : h('a', { class: 'chip', href: href(dep) }, dep)), more > 0 && ` +${more}`);
}

/** One overflow menu per row; only what this viewer may do. Outside click / focus-out close it; Esc is handled by popups.js. */
function rowMenu(sigil, reload) {
  const close = () => { menu.open = false; };
  const act = (label, fn) => h('button', { type: 'button', class: 'menu-item', onclick: () => { close(); fn(); } }, label);
  const download = (label, hint, url, file) => h('a', { class: 'menu-item', href: url, download: file, onclick: close },
    h('span', {}, label), h('span', { class: 'muted' }, hint));
  const items = [
    !sigil.broken && session.can_create && act('Fork', () => forkSigil(sigil.name, sigil.collection)),
    !sigil.broken && download('Export archive', '.zip', api.exportUrl(sigil.name), `${sigil.name}.zip`),
    !sigil.broken && download('Export for web', 'main.py runner', api.exportWebUrl(sigil.name), `${sigil.name}-web.zip`),
    sigil.access?.manage && act('Settings', async () => (await settingsDialog(sigil.name, sigil.collection)) && reload()),
  ].filter(Boolean);
  if (!items.length) return null;
  const menu = h('details', { class: 'menu row-menu' },
    h('summary', { class: 'btn btn-quiet', 'aria-haspopup': 'menu', 'aria-label': `Actions for ${sigil.name}`, title: 'Actions' }, icon('more')),
    h('div', { class: 'menu-list menu-right' }, items));
  return h('div', { class: 'repo-actions' }, menu);
}

export function row(sigil, { reload, pickCollection }) {
  const { access } = sigil;
  const actions = rowMenu(sigil, reload);
  const rich = preferences.rich_rows; // account preference; off = the compact row
  if (sigil.broken) {
    return h('li', { class: 'repo-row repo-broken' },
      h('div', { class: 'repo-main' }, h('div', { class: 'repo-title' }, h('strong', {}, sigil.name), h('span', { class: 'chip chip-warn' }, 'Unreadable')),
        h('p', { class: 'repo-desc' }, sigil.broken)), actions);
  }
  return h('li', { class: 'repo-row' },
    h('div', { class: 'repo-main' },
      h('div', { class: 'repo-title' }, h('a', { href: href(sigil.name) }, sigil.name),
        sigil.version && h('span', { class: 'muted' }, `v${sigil.version}`), badges(sigil)),
      sigil.description && h('p', { class: 'repo-desc' }, sigil.description),
      h('div', { class: 'repo-meta' },
        h('span', {}, `${plural(sigil.commands, 'command')} · ${plural(sigil.scripts, 'script')}`),
        sigil.collection && (pickCollection
          ? h('button', { type: 'button', class: 'tag', onclick: () => pickCollection(sigil.collection.id) }, sigil.collection.path)
          : h('span', { class: 'tag' }, sigil.collection.path)), // no list to filter here (team page): plain text, not a dead button
        sigil.open_issues > 0 && h('a', { class: 'muted issue-count', href: issueHref(sigil.name) },
          icon('issue-open', { size: 14 }), ` ${sigil.open_issues} open`),
        session.enabled && access?.owner && h('span', {}, access.owner_team && access.visibility === 'public'
          ? `${access.owner_team.name} · by ${access.owner}` : `by ${access.owner}`), // a private team sigil already shows its team in the chip
        dependencies(sigil),
        rich && sigil.author && h('span', {}, `Author ${sigil.author}`),
        rich && sigil.used_by > 0 && h('span', {}, `Used by ${sigil.used_by}`),
        rich && h('span', {}, 'Updated ', when(sigil.updated)))),
    actions);
}
