import { api } from '../api.js';
import { h, setChildren } from '../dom.js';
import { signOut } from './account.js';
import { confirmDialog } from './dialog.js';
import { toast, toastError } from './toast.js';

export const plural = (n, noun) => `${n} ${noun}${n === 1 ? '' : 's'}`;

const UNITS = [['day', 86400], ['hour', 3600], ['minute', 60]];

/** "just now", "5 minutes ago", "3 days ago", or "in 2 days" for the future; '' when there is no date. */
export function timeAgo(iso, now = Date.now()) {
  const then = Date.parse(iso ?? '');
  if (Number.isNaN(then)) return '';
  const seconds = Math.round((now - then) / 1000);
  const abs = Math.abs(seconds);
  const [unit, size] = UNITS.find(([, s]) => abs >= s) ?? [];
  if (!unit) return 'just now';
  const text = plural(Math.floor(abs / size), unit);
  return seconds < 0 ? `in ${text}` : `${text} ago`;
}

const BROWSERS = [[/Edg\//, 'Edge'], [/OPR\/|Opera/, 'Opera'], [/Firefox\//, 'Firefox'], [/Chrome\/|Chromium\//, 'Chrome'], [/Safari\//, 'Safari'], [/curl\//, 'curl'], [/python-requests|urllib|httpx/i, 'Python']];
const SYSTEMS = [[/Android/, 'Android'], [/iPhone|iPad|iOS/, 'iOS'], [/Windows/, 'Windows'], [/Mac OS X|Macintosh/, 'macOS'], [/CrOS/, 'ChromeOS'], [/Linux|X11/, 'Linux']];

/** Best guess at "Firefox on Linux" from a User-Agent string; "Unknown device" when nothing is recognisable. */
export function guessDevice(userAgent = '') {
  const browser = BROWSERS.find(([re]) => re.test(userAgent))?.[1];
  const system = SYSTEMS.find(([re]) => re.test(userAgent))?.[1];
  if (browser && system) return `${browser} on ${system}`;
  return browser ?? system ?? 'Unknown device';
}

function sessionRow(s, revoke) {
  return h('li', { class: 'member-row' },
    h('div', { class: 'row-main' },
      h('div', { class: 'member-name' }, h('strong', {}, guessDevice(s.user_agent)), s.current && h('span', { class: 'chip chip-accent' }, 'This device')),
      h('div', { class: 'muted row-meta' }, `Signed in ${timeAgo(s.created)} · last active ${timeAgo(s.last_seen)}`)),
    h('div', { class: 'row-actions' }, h('button', { type: 'button', class: 'btn-danger', onclick: () => revoke(s),
      'aria-label': `Revoke session: ${guessDevice(s.user_agent)}` }, s.current ? 'Sign out' : 'Revoke')));
}

/** The "Active sessions" block of the Security panel; loads itself, reloads after each change. */
export function sessionList() {
  const list = h('ul', { class: 'member-list' }, h('li', { class: 'member-row muted' }, 'Loading sessions…'));
  const others = h('button', { type: 'button', class: 'btn-danger', hidden: true, onclick: signOutOthers });
  const root = h('div', {}, h('div', { class: 'panel-body session-head' },
    h('div', {}, h('h3', {}, 'Active sessions')), others), list);

  async function load() {
    try {
      const sessions = await api.account.sessions();
      others.hidden = sessions.length < 2;
      others.textContent = `Sign out ${plural(sessions.length - 1, 'other session')}`;
      setChildren(list, sessions.map((s) => sessionRow(s, revoke)));
    } catch (e) { setChildren(list, h('li', { class: 'member-row error', role: 'alert' }, e.message)); }
  }
  async function revoke(s) {
    const message = s.current ? 'This signs you out of this browser.' : `${guessDevice(s.user_agent)} will be signed out.`;
    if (!await confirmDialog(message, { title: s.current ? 'Sign out?' : 'Revoke session?', confirmLabel: s.current ? 'Sign out' : 'Revoke', danger: true })) return;
    if (s.current) return signOut(); // the normal sign-out also reloads the page
    try {
      await api.account.revokeSession(s.id);
      toast('Session revoked', 'success');
      await load();
    } catch (e) { toastError(e); }
  }
  async function signOutOthers() {
    if (!await confirmDialog('Every other browser and device will have to sign in again.', { title: 'Sign out other sessions?', confirmLabel: 'Sign out others', danger: true })) return;
    try { await api.account.revokeOtherSessions(); toast('Other sessions signed out', 'success'); await load(); } catch (e) { toastError(e); }
  }
  load();
  return root;
}
