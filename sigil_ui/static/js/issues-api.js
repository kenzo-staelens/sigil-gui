import { qs, request } from './api.js';

const root = (sigil) => `/api/sigils/${encodeURIComponent(sigil)}`;
const base = (sigil) => `${root(sigil)}/issues`;
const one = (sigil, number) => `${base(sigil)}/${number}`;
const label = (sigil, name) => `${root(sigil)}/labels/${encodeURIComponent(name)}`;

export const issuesApi = {
  /** {state, q, label, assignee, page, per_page} -> {items, total, pages, page, per_page, counts:{open, closed}} */
  list: (sigil, params) => request('GET', base(sigil) + qs(params)),
  counts: (sigil) => request('GET', `${base(sigil)}/count`),
  get: (sigil, number) => request('GET', one(sigil, number)),
  create: (sigil, { title, body, labels }) => request('POST', base(sigil), { json: { title, body, labels } }),
  /** Any of {title, body, labels, assignees, state}; state 'closed' with resolution 'resolved' closes as resolved. */
  update: (sigil, number, changes) => request('PATCH', one(sigil, number), { json: changes }),
  remove: (sigil, number) => request('DELETE', one(sigil, number)),
  comment: (sigil, number, body) => request('POST', `${one(sigil, number)}/comments`, { json: { body } }),
  editComment: (sigil, number, id, body) => request('PATCH', `${one(sigil, number)}/comments/${id}`, { json: { body } }),
  deleteComment: (sigil, number, id) => request('DELETE', `${one(sigil, number)}/comments/${id}`),
  /** {scope: all-visible|mine, q, state, label, assignee, page, per_page}; items carry `sigil`. */
  all: (params) => request('GET', `/api/issues${qs(params)}`),
  /** Usernames who can view the sigil and match q (at most 10). */
  assignable: (sigil, q) => request('GET', `${root(sigil)}/assignable${qs({ q })}`),
  /** Label catalogue: [{name, color, description, count_open, can_edit}]; can_edit is per row. */
  labels: (sigil) => request('GET', `${root(sigil)}/labels`),
  saveLabel: (sigil, name, changes) => request('PUT', label(sigil, name), { json: changes }), // {color?, description?}
  renameLabel: (sigil, name, to) => request('PATCH', label(sigil, name), { json: { name: to } }),
  deleteLabel: (sigil, name) => request('DELETE', label(sigil, name)),
};

export const notificationsApi = {
  /** {unread: 1, page, per_page} -> {items, total, pages, page, per_page, unread} */
  list: (params) => request('GET', `/api/notifications${qs(params)}`),
  count: () => request('GET', '/api/notifications/count'),
  markRead: (ids) => request('POST', '/api/notifications/read', { json: { ids } }),
  markAll: () => request('POST', '/api/notifications/read', { json: { all: true } }),
};

export const LIMITS = { title: 200, body: 20000, comment: 10000, labels: 5, label: 30, assignees: 5, description: 100 };

/** Issue UI exists only when the server says so (`issues` flag of /api/auth/me). */
export const issuesEnabled = (session) => session?.issues === true;

/** Deep link to one issue (or the issues tab when number is omitted). */
export const issueHref = (sigil, number) =>
  `#/sigil/${encodeURIComponent(sigil)}?tab=issues${number ? `&issue=${number}` : ''}`;

/** A sentence for the user; the server's own text is kept for validation errors (422), which it writes for people. */
export function describeError(error) {
  if (error.status === 401) return 'Sign in to do that.';
  if (error.status === 403) return 'You are not allowed to do that.';
  if (error.status === 404) return 'This issue or sigil does not exist, or you cannot see it.';
  return error.message ?? String(error);
}

/** Accounts are on and nobody is signed in. (With accounts off there is no sign-in to offer.) */
export const isGuest = (session) => Boolean(session?.enabled && !session.user);
