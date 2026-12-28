import { h, setChildren } from '../dom.js';
import { pager } from '../components/find-form.js';
import { icon } from '../components/icons.js';
import { when } from '../components/issue-list.js';
import { refreshNotificationCount } from '../components/notification-bell.js';
import { toastError } from '../components/toast.js';
import { describeError, isGuest, issueHref, issuesEnabled, notificationsApi } from '../issues-api.js';
import { session } from '../session.js';

const PER_PAGE = 20;
const KIND_ICON = { mention: 'comment', assigned: 'person', comment: 'comment', state: 'check' };
const KIND_VERB = { mention: 'mentioned you in', assigned: 'assigned you to', comment: 'commented on', state: 'changed the state of' };

/** "actor mentioned you in sigil #N title" with the actor bold and the issue reference in mono. */
const sentence = (item) => [
  h('strong', {}, item.actor), ` ${KIND_VERB[item.kind] ?? 'updated'} `,
  h('span', { class: 'mono' }, `${item.sigil} #${item.number}`), ` ${item.title}`,
];

/** One notification. Clicking it marks it read and follows the link to the issue (same tab). */
function notificationRow(item, onRead) {
  return h('li', { class: `notif-row${item.read ? '' : ' unread'}` },
    h('a', { class: 'notif-link', href: issueHref(item.sigil, item.number), onclick: () => { if (!item.read) onRead(item); } },
      h('span', { class: 'notif-kind muted' }, icon(KIND_ICON[item.kind] ?? 'comment')),
      h('div', { class: 'notif-main' },
        h('div', { class: 'notif-title' }, sentence(item)),
        item.excerpt ? h('div', { class: 'notif-excerpt muted' }, item.excerpt) : null),
      h('div', { class: 'notif-side muted' },
        !item.read && h('span', { class: 'notif-dot', role: 'img', 'aria-label': 'Unread' }),
        when(item.created))));
}

/** #/notifications?unread=1&page=N : the Unread / All tabs are plain links (the router remounts on hash change). */
export function mount(container, { query = {} } = {}) {
  if (!issuesEnabled(session)) {
    setChildren(container, h('div', { class: 'page' }, h('div', { class: 'empty' }, h('strong', {}, 'Notifications are not enabled on this server.'))));
    return {};
  }
  if (isGuest(session)) {
    setChildren(container, h('div', { class: 'page' }, h('div', { class: 'empty' },
      h('strong', {}, 'Sign in to see notifications.'), h('a', { href: '#/login' }, 'Sign in'))));
    return {};
  }
  const unreadOnly = query.unread === '1';
  const page = Math.max(1, Number(query.page) || 1);
  let alive = true;
  let ticket = 0;
  const tabs = h('div', { class: 'notif-tabs', role: 'group', 'aria-label': 'Notification filter' });
  const markAll = h('button', { type: 'button', onclick: async () => {
    try {
      await notificationsApi.markAll();
      await refreshNotificationCount();
      draw();
    } catch (error) {
      toastError(new Error(describeError(error)));
    }
  } }, 'Mark all as read');
  const list = h('div');

  const onRead = (item) => {
    notificationsApi.markRead([item.id]).then(refreshNotificationCount).catch(() => {});
  };

  async function draw() {
    const mine = ++ticket;
    let data;
    try {
      data = await notificationsApi.list({ unread: unreadOnly ? 1 : '', page, per_page: PER_PAGE });
    } catch (error) {
      if (alive && mine === ticket) setChildren(list, h('div', { class: 'banner banner-error', role: 'alert' }, describeError(error)));
      return;
    }
    if (!alive || mine !== ticket) return;
    markAll.disabled = data.unread === 0;
    setChildren(tabs,
      h('a', { href: '#/notifications?unread=1', 'aria-current': unreadOnly ? 'page' : null }, `Unread ${data.unread}`),
      h('a', { href: '#/notifications', 'aria-current': unreadOnly ? null : 'page' }, 'All'));
    if (!data.items.length) {
      setChildren(list, h('div', { class: 'empty empty-compact' }, h('strong', {}, 'No notifications')));
      return;
    }
    const go = (target) => {
      const params = new URLSearchParams(Object.entries({ unread: unreadOnly ? '1' : '', page: target > 1 ? target : '' }).filter(([, v]) => v));
      location.hash = `#/notifications${params.size ? `?${params}` : ''}`;
    };
    setChildren(list,
      h('ul', { class: 'notif-list' }, data.items.map((item) => notificationRow(item, onRead))),
      pager(data.page, data.pages, go));
  }

  setChildren(container, h('div', { class: 'page page-wide' },
    h('div', { class: 'page-head' }, h('div', {}, h('h1', {}, 'Notifications')), h('div', { class: 'page-actions' }, markAll)),
    tabs, list));
  draw();
  return { unmount: () => { alive = false; } };
}
