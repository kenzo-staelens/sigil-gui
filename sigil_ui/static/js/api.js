export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

export async function request(method, url, { json, raw } = {}) {
  const init = { method, headers: {} };
  if (json !== undefined) {
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(json);
  }
  if (raw !== undefined) init.body = raw;
  let response;
  try {
    response = await fetch(url, init);
  } catch {
    throw new ApiError(0, 'Cannot reach the server. Is it still running?');
  }
  if (response.status === 204) return null;
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new ApiError(response.status, data.error ?? response.statusText);
    error.body = data; // a 409 from collections carries {children, sigils}
    throw error;
  }
  return data;
}

/** Query string of the params that are not blank: '?a=1&b=2', or '' when none. */
export const qs = (params) => {
  const text = new URLSearchParams(Object.entries(params ?? {}).filter(([, v]) => v !== '' && v != null)).toString();
  return text ? `?${text}` : '';
};

const sigil = (name) => `/api/sigils/${encodeURIComponent(name)}`;

export const api = {
  schema: () => request('GET', '/api/schema'),
  listSigils: () => request('GET', '/api/sigils'),
  /** One page of sigils: {scope, q, collection, page, per_page} -> {items, total, pages, collections}. */
  search: (params) => request('GET', `/api/search${qs(params)}`),
  users: (q) => request('GET', `/api/users?q=${encodeURIComponent(q)}`),
  /** focus: a sigil name to limit the graph to it and its neighbours; omitted = the whole graph. */
  graph: (focus) => request('GET', `/api/graph${qs({ focus })}`),
  getSigil: (name) => request('GET', sigil(name)),
  /** owner_team: a team id to own the sigil as that team (you must be a member); omitted = you. */
  createSigil: (name, collectionId, ownerTeam) => request('POST', '/api/sigils', { json: { name, collection_id: collectionId ?? null, owner_team: ownerTeam ?? null } }),
  saveSigil: (name, view, revision) => request('PUT', sigil(name), { json: { view, revision } }),
  forkSigil: (name, newName, collectionId, ownerTeam) => request('POST', `${sigil(name)}/fork`, { json: { name: newName, collection_id: collectionId ?? null, owner_team: ownerTeam ?? null } }),
  deleteSigil: (name) => request('DELETE', sigil(name)),
  validate: (name, view) => request('POST', `${sigil(name)}/validate`, { json: view }),
  checkPython: (text) => request('POST', '/api/check/python', { json: { text } }),
  me: () => request('GET', '/api/auth/me'),
  login: (username, password) => request('POST', '/api/auth/login', { json: { username, password } }),
  register: (username, password) => request('POST', '/api/auth/register', { json: { username, password } }),
  logout: () => request('POST', '/api/auth/logout', { json: {} }),
  changePassword: (current, next) => request('PUT', '/api/auth/password', { json: { current, new: next } }),
  resetPassword: (token, password) => request('POST', '/api/auth/reset', { json: { token, password } }),
  account: {
    get: () => request('GET', '/api/account'),
    /** Needs the current password; ends the account and its sessions. */
    delete: (password) => request('DELETE', '/api/account', { json: { password } }),
    /** blob keeps its own type as Content-Type (fetch sets it for a Blob body). */
    setAvatar: (blob) => request('PUT', '/api/account/avatar', { raw: blob }),
    removeAvatar: () => request('DELETE', '/api/account/avatar'),
    setPreferences: (changes) => request('PUT', '/api/account/preferences', { json: changes }),
    sessions: () => request('GET', '/api/account/sessions'),
    revokeSession: (id) => request('DELETE', `/api/account/sessions/${encodeURIComponent(id)}`),
    revokeOtherSessions: () => request('DELETE', '/api/account/sessions?others=1'),
    tokens: () => request('GET', '/api/account/tokens'),
    createToken: (name, expiresDays) => request('POST', '/api/account/tokens', { json: { name, expires_days: expiresDays || undefined } }),
    revokeToken: (id) => request('DELETE', `/api/account/tokens/${encodeURIComponent(id)}`),
    exportUrl: '/api/account/export',
  },
  teams: {
    mine: () => request('GET', '/api/teams'),
    /** One page of the viewer's teams (all teams for a site admin): {q, page, per_page} -> {items, total, pages, per_page}. */
    search: (params) => request('GET', `/api/teams/search${qs(params)}`),
    get: (id) => request('GET', `/api/teams/${id}`),
    members: (id, params) => request('GET', `/api/teams/${id}/members${qs(params)}`),
    create: (name) => request('POST', '/api/teams', { json: { name } }),
    rename: (id, name) => request('PUT', `/api/teams/${id}`, { json: { name } }),
    /** transferTo: username that takes over the team's sigils; the server answers 409 {error, sigils} without it when there are some. */
    remove: (id, transferTo) => request('DELETE', `/api/teams/${id}${transferTo ? `?transfer_to=${encodeURIComponent(transferTo)}` : ''}`),
    addMember: (id, name, role) => request('POST', `/api/teams/${id}/members`, { json: { name, role } }),
    setRole: (id, user, role) => request('PUT', `/api/teams/${id}/members/${encodeURIComponent(user)}`, { json: { role } }),
    removeMember: (id, user) => request('DELETE', `/api/teams/${id}/members/${encodeURIComponent(user)}`),
    transfer: (id, name) => request('PUT', `/api/teams/${id}/owner`, { json: { name } }),
  },
  sharing: (name) => request('GET', `${sigil(name)}/sharing`),
  /** Resolves {collection: {id, name, path} | null}. */
  setCollection: (name, collectionId) => request('PUT', `${sigil(name)}/collection`, { json: { collection_id: collectionId ?? null } }),
  collections: {
    /** {q, limit} -> {items, total}; items carry can_manage / can_use. */
    list: (params) => request('GET', `/api/collections${qs(params)}`),
    get: (id) => request('GET', `/api/collections/${id}`),
    create: (body) => request('POST', '/api/collections', { json: body }),
    patch: (id, changes) => request('PATCH', `/api/collections/${id}`, { json: changes }),
    /** Without cascade a non-empty collection answers 409 {children, sigils}. */
    remove: (id, cascade = false) => request('DELETE', `/api/collections/${id}${cascade ? '?cascade=1' : ''}`),
  },
  setSharing: (name, settings) => request('PUT', `${sigil(name)}/sharing`, { json: settings }),
  sigils: {
    /** owner: {owner_team?: team id | null, owner?: ...}; only the keys given are sent. */
    setOwner: (name, owner) => request('PUT', `${sigil(name)}/owner`, { json: owner }),
  },
  admin: {
    users: () => request('GET', '/api/admin/users'),
    createUser: (user) => request('POST', '/api/admin/users', { json: user }),
    updateUser: (name, changes) => request('PUT', `/api/admin/users/${encodeURIComponent(name)}`, { json: changes }),
    deleteUser: (name) => request('DELETE', `/api/admin/users/${encodeURIComponent(name)}`),
    /** Issues a one-time reset token for the user (answer carries it). */
    issueReset: (name) => request('POST', `/api/admin/users/${encodeURIComponent(name)}/reset`),
  },
  codeRender: (view) => request('POST', '/api/code/render', { json: view }),
  codeParse: (text) => request('POST', '/api/code/parse', { json: { text } }),
  importZip: (buffer, overwrite) =>
    request('POST', `/api/import${overwrite ? '?overwrite=1' : ''}`, { raw: buffer }),
  exportUrl: (name) => `${sigil(name)}/export`,
  exportWebUrl: (name) => `${sigil(name)}/export-web?base=${encodeURIComponent(location.origin)}`,
};
