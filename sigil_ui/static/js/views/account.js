import { api } from '../api.js';
import { signOut } from '../components/account.js';
import { avatar } from '../components/avatar.js';
import { avatarControls } from '../components/avatar-upload.js';
import { collectionField, usableCollections } from '../components/collection-field.js';
import { deleteAccountDialog } from '../components/delete-account-dialog.js';
import { changePasswordDialog } from '../components/password-dialog.js';
import { plural } from '../components/format.js';
import { sessionList } from '../components/session-list.js';
import { themeSelect } from '../components/theme.js';
import { tokenList } from '../components/token-list.js';
import { toastError } from '../components/toast.js';
import { h, setChildren } from '../dom.js';
import { preferences, savePreference } from '../preferences.js';
import { navigate } from '../router.js';
import { isAdmin, session } from '../session.js';
import { VISIBILITY_LABEL } from '../visibility.js';

const SECTIONS = [['preferences', 'Preferences'], ['security', 'Security'], ['tokens', 'Access tokens'], ['data', 'Your data'], ['session', 'Danger zone']];
const SAVED_MS = 2500;
const VISIBILITY_HELP = 'For sigils you create on your own. Sigils made in a team start private.';

const memberSince = (iso) => new Date(iso).toLocaleDateString(undefined, { year: 'numeric', month: 'long', day: 'numeric' });

/** A panel with an id (jump target) and a heading; body items follow. */
const panel = (id, title, ...body) => h('section', { class: 'panel', id: `account-${id}`, 'aria-labelledby': `account-${id}-h` },
  h('div', { class: 'panel-head' }, h('h2', { id: `account-${id}-h` }, title)), body);

/**
 * One auto-saving preference: label, control, help and an aria-live "Saved" note.
 * ``read``/``write`` move the value between the control and the preference; a refused save puts the old value back.
 */
function prefField({ key, label, help, control, element = control, read, write }) {
  const status = h('span', { class: 'pref-status', 'aria-live': 'polite' });
  let timer;
  let last = read();
  const say = (text, bad) => {
    clearTimeout(timer);
    status.textContent = text;
    status.classList.toggle('error', Boolean(bad));
    if (!bad) timer = setTimeout(() => { status.textContent = ''; }, SAVED_MS);
  };
  async function save() {
    const value = read();
    if (value === last) return;
    say('Saving…');
    try {
      await savePreference(key, value);
      last = value;
      say('Saved');
    } catch (e) {
      write(last);
      say(e.message, true);
      toastError(e);
    }
  }
  if (help) control.setAttribute('aria-describedby', `${control.id}-help`);
  return { save, row: h('div', { class: 'field pref-field' }, h('label', { for: control.id }, label, status), element, help && h('div', { class: 'help', id: `${control.id}-help` }, help)) };
}

const selectControl = (id, options, current) => h('select', { id },
  options.map(([value, text]) => h('option', { value, selected: value === current }, text)));

function bindSelect(key, id, label, options, help) {
  const control = selectControl(id, options, preferences[key]);
  const field = prefField({ key, label, help, control, read: () => control.value, write: (v) => { control.value = v; } });
  control.addEventListener('change', field.save);
  return field;
}

async function preferencesPanel() {
  const themeControl = themeSelect('pref-theme'); // same select as the account menu: one list, one current value
  const theme = prefField({ key: 'theme', label: 'Colour theme', control: themeControl, read: () => themeControl.value, write: (v) => { themeControl.value = v; } });
  themeControl.addEventListener('change', theme.save);
  const levels = Object.entries(VISIBILITY_LABEL);
  const visibility = bindSelect('default_visibility', 'pref-visibility', 'Default visibility for new sigils', levels, VISIBILITY_HELP);

  const picker = collectionField({ id: 'pref-collection', options: await usableCollections(), selectedId: preferences.default_collection_id, label: 'Default collection' });
  // unmatched text is not a value: it keeps the saved default, and blur puts the saved path back
  const collection = prefField({ key: 'default_collection_id', label: 'Default collection', control: picker.input, element: picker.element,
    read: () => (picker.pick() ? picker.pick().id : preferences.default_collection_id), write: (v) => picker.set(v) });
  picker.input.addEventListener('change', collection.save);
  picker.input.addEventListener('blur', () => { if (!picker.pick()) picker.set(preferences.default_collection_id); collection.save(); });

  const args = h('input', { id: 'pref-arguments', type: 'checkbox', checked: preferences.show_arguments });
  const argField = prefField({ key: 'show_arguments', label: 'Show arguments in the command graph',
    control: args, read: () => args.checked, write: (v) => { args.checked = v; } });
  args.addEventListener('change', argField.save);
  argField.row.classList.add('field-bool');
  argField.row.prepend(args); // checkbox first, label after, like the other boolean fields

  const rich = h('input', { id: 'pref-rich-rows', type: 'checkbox', checked: preferences.rich_rows });
  const richField = prefField({ key: 'rich_rows', label: 'Show author, usage and update time in lists',
    control: rich, read: () => rich.checked, write: (v) => { rich.checked = v; } });
  rich.addEventListener('change', richField.save);
  richField.row.classList.add('field-bool');
  richField.row.prepend(rich);

  const sharing = session.enabled;
  return panel('preferences', 'Preferences', h('div', { class: 'panel-body form' },
    theme.row, sharing && visibility.row, sharing && collection.row, argField.row, richField.row));
}

function securityPanel() {
  return panel('security', 'Security',
    h('div', { class: 'panel-body session-head' },
      h('div', {}, h('h3', {}, 'Password'), h('p', { class: 'muted' }, 'Changing it signs out every other browser and device.')),
      h('button', { type: 'button', onclick: changePasswordDialog }, 'Change password')),
    sessionList());
}

const dataPanel = () => panel('data', 'Your data', h('div', { class: 'panel-body session-head' },
  h('p', { class: 'muted' }, 'Zip of the sigils you own. Shared ones are excluded.'),
  h('a', { class: 'btn', href: api.account.exportUrl, download: 'sigils.zip' }, 'Download all my sigils (.zip)')));

const sessionPanel = () => panel('session', 'Danger zone',
  h('div', { class: 'panel-body session-actions' },
    h('button', { type: 'button', class: 'btn-danger', onclick: async () => { if (await deleteAccountDialog()) signOut(); } }, 'Delete account…')));

/** The side card; returns {element, mark(id)} where mark sets aria-current on the active section link. */
function identityCard(info) {
  const links = SECTIONS.map(([id, label]) => h('a', { href: `#/account/${id}`, 'data-section': id }, label));
  const mark = (id) => links.forEach((a) => (a.dataset.section === id ? a.setAttribute('aria-current', 'location') : a.removeAttribute('aria-current')));
  links.forEach((a) => a.addEventListener('click', (event) => {
    event.preventDefault();
    mark(a.dataset.section);
    document.getElementById(`account-${a.dataset.section}`)?.scrollIntoView({ block: 'start' });
  }));
  const avatarSlot = h('div', {}, avatar(session.user, 96));
  const element = h('aside', { class: 'profile-card account-side' }, avatarSlot,
    avatarControls(() => setChildren(avatarSlot, avatar(session.user, 96))),
    h('h1', {}, session.user),
    h('div', {}, h('span', { class: 'chip' }, isAdmin() ? 'Site admin' : 'User')),
    info?.created_at && h('p', { class: 'muted' }, `Member since ${memberSince(info.created_at)}`),
    info && h('p', { class: 'muted' }, `${plural(info.sigils, 'sigil')} · ${plural(info.teams, 'team')}`),
    h('nav', { class: 'section-nav', 'aria-label': 'Account sections' }, links));
  return { element, mark };
}

/** Account settings: preferences, security, tokens, data export, sign out. Your sigils and teams live in the navbar. */
export async function mount(container, { tab } = {}) {
  if (!session.user) { navigate('#/login'); return {}; }
  const info = await api.account.get().catch((e) => { toastError(e); return null; });
  if (info) Object.assign(preferences, info.preferences);
  const main = h('div', { class: 'profile-main' }, await preferencesPanel(), securityPanel(), panel('tokens', 'Access tokens', tokenList()), dataPanel(), sessionPanel());
  const side = identityCard(info);
  container.append(h('section', { class: 'page page-wide profile' }, side.element, main));
  // the section in view is marked (aria-current) as the page scrolls; a click marks it straight away
  const spy = new IntersectionObserver((entries) => {
    const visible = entries.find((e) => e.isIntersecting);
    if (visible) side.mark(visible.target.id.replace('account-', ''));
  }, { rootMargin: '0px 0px -70% 0px' });
  SECTIONS.forEach(([id]) => { const panelEl = document.getElementById(`account-${id}`); if (panelEl) spy.observe(panelEl); });
  if (SECTIONS.some(([id]) => id === tab)) {
    side.mark(tab);
    document.getElementById(`account-${tab}`)?.scrollIntoView({ block: 'start' });
  }
  return { unmount: () => spy.disconnect() };
}
