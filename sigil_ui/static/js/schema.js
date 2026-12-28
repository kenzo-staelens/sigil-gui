import { api } from './api.js';

/** Identifier fields (sigil name and version, argument dest, names): rendered in the mono style by renderForm. */
export const MONO_KEYS = new Set(['name', 'version', 'dest']);

let cached = null;

/** The UI schema is derived server-side from sigil + argparse; fetched once. */
export async function getSchema() {
  cached ??= await api.schema();
  return cached;
}
