import { api } from '../api.js';
import { h, setChildren } from '../dom.js';
import { navigate } from '../router.js';
import { isAdmin, loadSession, session } from '../session.js';
import { avatar } from './avatar.js';
import { icon } from './icons.js';
import { notificationBell, stopNotificationBell } from './notification-bell.js';
import { themeCycleButton, themeMenuItem } from './theme.js';
import { toastError } from './toast.js';

export async function signOut() {
  try { await api.logout(); } catch (e) { return toastError(e); }
  await loadSession();
  renderAccount();
  navigate('#/');
  location.reload(); // drop everything that was fetched with the old identity
}

// dropdowns (every details.menu, also the row menus) close on outside click and focus leaving them.
// Esc goes through the popup stack (popups.js), which returns focus to the summary button.
const closeMenusExcept = (target) => document.querySelectorAll('details.menu[open]').forEach((m) => { if (!m.contains(target)) m.open = false; });
document.addEventListener('click', (e) => closeMenusExcept(e.target));
document.addEventListener('focusin', (e) => closeMenusExcept(e.target));
document.addEventListener('toggle', (e) => {
  const menu = e.target;
  if (!menu.matches?.('details.menu') || !menu.open) return; // toggle does not bubble: the capture listener sees every menu
  track({ isOpen: () => menu.open, close: () => { menu.open = false; menu.querySelector('summary').focus(); } });
}, true);

// Sign in / Register are redundant on the sign-in page itself
const syncGuestButtons = () => document.querySelectorAll('.guest-auth').forEach((a) => { a.hidden = location.hash.startsWith('#/login'); });
window.addEventListener('hashchange', syncGuestButtons);

/** The GitHub-style account dropdown: who you are, your pages, sign out. */
function userMenu() {
  const close = () => { menu.open = false; };
  const link = (label, href) => h('a', { class: 'menu-item', href, onclick: close }, label);
  const menu = h('details', { class: 'menu user-menu' },
    h('summary', { class: 'user-button', 'aria-haspopup': 'menu', 'aria-label': `Account menu of ${session.user}` },
      avatar(session.user, 26), h('span', { class: 'user-name' }, session.user), icon('chevron-down', { size: 12 })),
    h('div', { class: 'menu-list menu-right' },
      h('div', { class: 'menu-head' }, h('span', { class: 'muted' }, 'Signed in as'), h('strong', {}, session.user), isAdmin() && h('span', { class: 'chip' }, 'site admin')),
      link('Your profile', '#/account'), link('Your teams', '#/teams'),
      isAdmin() && link('Administration', '#/admin'),
      h('hr', { class: 'menu-sep' }),
      themeMenuItem(),
      h('hr', { class: 'menu-sep' }),
      h('button', { type: 'button', class: 'menu-item', onclick: signOut }, 'Sign out')));
  return menu;
}

/** Topbar: account dropdown (theme inside), or for visitors sign in/register plus a compact theme button. */
export function renderAccount() {
  const slot = document.getElementById('account');
  const nav = document.querySelector('nav[aria-label="Main"]');
  nav.querySelectorAll('[data-nav="teams"], [data-nav="issues"]').forEach((a) => a.remove());
  nav.querySelector('[data-nav="repository"]').hidden = session.enabled && !session.user; // guests have no dashboard: "/" sends them to search
  if (session.issues) nav.append(h('a', { href: '#/issues', 'data-nav': 'issues' }, 'Issues'));
  if (session.enabled && session.user) {
    nav.append(h('a', { href: '#/teams', 'data-nav': 'teams' }, 'Teams'));
    return setChildren(slot, session.issues && notificationBell(), userMenu());
  }
  stopNotificationBell();
  setChildren(slot,
    session.enabled && h('a', { class: 'btn btn-primary guest-auth', href: '#/login' }, 'Sign in'),
    session.enabled && session.registration && h('a', { class: 'btn guest-auth', href: '#/login/register' }, 'Register'),
    themeCycleButton());
  syncGuestButtons();
}
