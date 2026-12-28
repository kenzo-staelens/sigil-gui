import { api } from './api.js';

/** Who is using the UI: {enabled, user, role, can_create, registration, issues}. `enabled` false = sign-in is off (single user mode). */
export const session = { enabled: false, user: null, role: 'anonymous', can_create: true, registration: false, issues: false };

export async function loadSession() {
  Object.assign(session, await api.me());
  return session;
}

export const isAdmin = () => session.role === 'admin' && session.enabled;
