import { h } from '../dom.js';
import { notificationsApi } from '../issues-api.js';
import { icon } from './icons.js';

const POLL_MS = 60_000;
let timer = 0;
let link = null; // the bell currently in the navbar, null when signed out

const paint = (unread) => {
  if (!link) return;
  link.setAttribute('aria-label', unread ? `Notifications, ${unread} unread` : 'Notifications');
  const badge = link.querySelector('.notif-badge');
  badge.hidden = !unread;
  badge.textContent = unread > 99 ? '99+' : String(unread);
};

/** Re-reads the unread count (also called by the notifications page after it marks items read). */
export async function refreshNotificationCount() {
  if (!link) return;
  try {
    paint((await notificationsApi.count()).unread);
  } catch {
    // offline or signed out: keep the last value, the next poll tries again
  }
}

function stop() { clearInterval(timer); timer = 0; }

function start() {
  stop();
  if (document.hidden) return; // a hidden tab does not poll; visibilitychange restarts it
  refreshNotificationCount();
  timer = setInterval(refreshNotificationCount, POLL_MS);
}

document.addEventListener('visibilitychange', () => { if (link) (document.hidden ? stop() : start()); });

/** The bell link for the navbar (href #/notifications, badge with the unread count). Starts polling. */
export function notificationBell() {
  link = h('a', { class: 'notif-bell', href: '#/notifications', 'data-nav': 'notifications', 'aria-label': 'Notifications' },
    icon('bell', { size: 16 }), h('span', { class: 'notif-badge', hidden: true }));
  start();
  return link;
}

/** Signed out: forget the bell and stop polling. */
export function stopNotificationBell() {
  stop();
  link = null;
}
