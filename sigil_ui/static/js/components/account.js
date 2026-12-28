import { api } from '../api.js';
import { h, setChildren } from '../dom.js';
import { navigate } from '../router.js';
import { isAdmin, loadSession, session } from '../session.js';
import { avatar } from './avatar.js';
import { icon } from './icons.js';
import { dropdown, menuItem, menuSeparator } from './menu.js';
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

// Sign in / Register are redundant on the sign-in page itself
const syncGuestButtons = () => document.querySelectorAll('.guest-auth').forEach((a) => { a.hidden = location.hash.startsWith('#/login'); });
window.addEventListener('hashchange', syncGuestButtons);

/** The GitHub-style account dropdown: who you are, your pages, theme, sign out. */
function userMenu() {
  return dropdown({
    label: `Account menu of ${session.user}`,
    summaryClass: 'user-button',
    summaryContent: [avatar(session.user, 26), h('span', { class: 'user-name' }, session.user), icon('chevron-down', { size: 12 })],
    items: [
      h('div', { class: 'menu-head' }, h('span', { class: 'muted' }, 'Signed in as'), h('strong', {}, session.user), isAdmin() && h('span', { class: 'chip' }, 'site admin')),
      menuItem('Your profile', null, { href: '#/account' }),
      menuItem('Your teams', null, { href: '#/teams' }),
      isAdmin() && menuItem('Administration', null, { href: '#/admin' }),
      menuSeparator(),
      themeMenuItem(),
      menuSeparator(),
      menuItem('Sign out', null, { onclick: signOut }),
    ],
  });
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
