import { h } from '../dom.js';
import { track } from './popups.js';

/**
 * Shared behaviour of every `details.menu` dropdown, installed once for the whole page:
 * a click outside or on a menu item, and focus leaving the menu, close it. Esc goes through the popup stack (popups.js),
 * which every open menu joins here (`toggle` does not bubble, so the capture listener sees each one).
 */
const openMenus = () => document.querySelectorAll('details.menu[open]');
const closeMenusExcept = (target) => openMenus().forEach((m) => { if (!m.contains(target)) m.open = false; });

document.addEventListener('click', (e) => {
  openMenus().forEach((m) => { if (!m.contains(e.target) || e.target.closest('.menu-item')) m.open = false; });
});
document.addEventListener('focusin', (e) => closeMenusExcept(e.target));
document.addEventListener('focusout', (e) => {
  // relatedTarget is null when focus goes nowhere (some browsers do not focus buttons on click): keep the menu then
  if (e.relatedTarget) closeMenusExcept(e.relatedTarget);
});
document.addEventListener('toggle', (e) => {
  const menu = e.target;
  if (!menu.matches?.('details.menu') || !menu.open) return;
  track({ isOpen: () => menu.open, close: () => { menu.open = false; menu.querySelector('summary').focus(); } });
}, true);

/** A dropdown. `summaryContent` is the button's content; `items` are `menuItem()` / `menuSeparator()` results (falsy entries are skipped).
 * Pass `title` (a short word such as "More") only when the summary is icon-only. `summaryClass` replaces the button class,
 * `menuClass` adds a class to the list, `onToggle` runs when the menu opens or closes. */
export function dropdown({ label, summaryContent, items, right = true, quiet = false, title, summaryClass, menuClass, onToggle }) {
  return h('details', { class: 'menu', ontoggle: onToggle },
    h('summary', { class: summaryClass ?? (quiet ? 'btn btn-quiet' : 'btn'), 'aria-haspopup': 'menu', 'aria-label': label, title }, summaryContent),
    h('div', { class: [right ? 'menu-list menu-right' : 'menu-list', menuClass].filter(Boolean).join(' ') }, items));
}

/** A row in a dropdown: bold label, optional muted hint. Pass `href` for a link, `onclick` for an action. */
export function menuItem(label, hint, { href, download, onclick, disabled } = {}) {
  const body = [h('span', {}, label), hint && h('span', { class: 'muted' }, hint)];
  return href
    ? h('a', { class: 'menu-item', href, download, onclick }, body)
    : h('button', { type: 'button', class: 'menu-item', disabled, onclick }, body);
}

export const menuSeparator = () => h('hr', { class: 'menu-sep' });
