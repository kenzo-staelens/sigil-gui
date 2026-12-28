import { h } from '../dom.js';
import { icon } from './icons.js';
import { session } from '../session.js';
import { preferences, savePreference } from '../preferences.js';
import { toastError } from './toast.js';

const KEY = 'sigil-ui-theme';
export const THEMES = [['', 'Match system'], ['dark', 'Dark'], ['light', 'Light'], ['paper', 'Paper'], ['midnight', 'Midnight'], ['cobalt', 'Cobalt'], ['crimson', 'Crimson']];
const labelOf = (value) => THEMES.find(([v]) => v === value)?.[1] ?? value;

/** The theme in use: the account's preference when signed in, otherwise this browser's choice. */
export const currentTheme = () => (session.user ? preferences.theme : localStorage.getItem(KEY) ?? '');

/**
 * The only place a theme changes: the document, this browser's memory, and a `sigil-theme` event that every theme control listens to.
 * Does not save to the account; chooseTheme() does that.
 */
export function applyTheme(value) {
  document.documentElement.dataset.theme = value;
  localStorage.setItem(KEY, value);
  document.dispatchEvent(new CustomEvent('sigil-theme', { detail: value }));
}

// one listener for every control (no per-control listeners to clean up): <select class="theme-select"> and the cycle button
document.addEventListener('sigil-theme', ({ detail: value }) => {
  document.querySelectorAll('select.theme-select').forEach((s) => { s.value = value; });
  document.querySelectorAll('button.theme-cycle').forEach((b) => describe(b, value));
});

/** A theme picked from a control: show it now; when signed in, save it to the account and put the account's value back if refused. */
function chooseTheme(value) {
  applyTheme(value);
  if (session.user) savePreference('theme', value).catch((e) => { applyTheme(preferences.theme); toastError(e); });
}

/** The one theme <select> (all of THEMES, initialised from currentTheme()). The caller binds its change handler. */
export function themeSelect(id) {
  const select = h('select', { class: 'theme-select', id }, THEMES.map(([value, label]) => h('option', { value }, label)));
  select.value = currentTheme();
  return select;
}

/** The account menu row: a labelled theme select that applies and saves on change. */
export function themeMenuItem() {
  const select = themeSelect('menu-theme');
  select.addEventListener('change', () => chooseTheme(select.value));
  return h('label', { class: 'menu-theme', for: 'menu-theme' }, h('span', {}, 'Theme'), select);
}

function describe(button, value) {
  button.title = `Theme: ${labelOf(value)}`;
  button.setAttribute('aria-label', `Theme: ${labelOf(value)} (click for the next one)`);
}

/** Compact icon button for visitors without an account menu: each click shows the next theme. */
export function themeCycleButton() {
  const button = h('button', { type: 'button', class: 'btn btn-quiet btn-icon theme-cycle',
    onclick: () => chooseTheme(THEMES[(THEMES.findIndex(([v]) => v === currentTheme()) + 1) % THEMES.length][0]) }, icon('contrast'));
  describe(button, currentTheme());
  return button;
}
