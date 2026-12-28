import { api } from './api.js';
import { applyTheme } from './components/theme.js';
import { session } from './session.js';

/** The signed-in account's server-side preferences; defaults until loadPreferences() has run (or when signed out). */
export const preferences = { theme: '', default_visibility: 'private', default_collection_id: null, show_arguments: false, rich_rows: true };

/** Call once after loadSession(). Applies the account's theme (even "system", so a stale local choice cannot win). Never throws: preferences are optional. */
export async function loadPreferences() {
  if (!session.enabled || !session.user) return preferences;
  try {
    Object.assign(preferences, (await api.account.get()).preferences);
    applyTheme(preferences.theme);
  } catch { /* keep the defaults; the account page reports real errors */ }
  return preferences;
}

/** Save one preference. Rejects with the server's message on a bad value (the caller reverts its control). */
export async function savePreference(key, value) {
  Object.assign(preferences, await api.account.setPreferences({ [key]: value }));
  if (key === 'theme') applyTheme(preferences.theme);
  return preferences;
}
