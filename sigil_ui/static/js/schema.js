import { api } from './api.js';

let cached = null;

/** The UI schema is derived server-side from sigil + argparse; fetched once. */
export async function getSchema() {
  cached ??= await api.schema();
  return cached;
}
