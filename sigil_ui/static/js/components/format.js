import { h } from '../dom.js';

/** "1 command", "2 commands": the one place plurals are made (design doc 6). */
export const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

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

/** A <time> element with the relative text and the full date as its tooltip. */
export const when = (iso) => h('time', { datetime: iso, title: new Date(iso).toLocaleString() }, timeAgo(iso));
