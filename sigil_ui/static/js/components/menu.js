import { h } from '../dom.js';

/**
 * Shared behaviour of every `details.menu` dropdown, installed once for the whole page:
 * a click outside or on a menu item, and focus leaving the menu, close it. Esc is handled by popups.js.
 */
const openMenus = () => document.querySelectorAll('details.menu[open]');

document.addEventListener('click', (e) => {
  openMenus().forEach((m) => { if (!m.contains(e.target) || e.target.closest('.menu-item')) m.open = false; });
});
document.addEventListener('focusout', (e) => {
  // relatedTarget is null when focus goes nowhere (some browsers do not focus buttons on click): keep the menu then
  if (e.relatedTarget) openMenus().forEach((m) => { if (!m.contains(e.relatedTarget)) m.open = false; });
});

/** A dropdown. `summaryContent` is the button's content; `items` are `menuItem()` / `menuSeparator()` results (falsy entries are skipped).
 * Pass `title` (a short word such as "More") only when the summary is icon-only. */
export function dropdown({ label, summaryContent, items, right = true, quiet = false, title }) {
  return h('details', { class: 'menu' },
    h('summary', { class: quiet ? 'btn btn-quiet' : 'btn', 'aria-haspopup': 'menu', 'aria-label': label, title }, summaryContent),
    h('div', { class: right ? 'menu-list menu-right' : 'menu-list' }, items));
}

/** A row in a dropdown: bold label, optional muted hint. Pass `href` for a link, `onclick` for an action. */
export function menuItem(label, hint, { href, download, onclick, disabled } = {}) {
  const body = [h('span', {}, label), hint && h('span', { class: 'muted' }, hint)];
  return href
    ? h('a', { class: 'menu-item', href, download, onclick }, body)
    : h('button', { type: 'button', class: 'menu-item', disabled, onclick }, body);
}

export const menuSeparator = () => h('hr', { class: 'menu-sep' });
