import { h, setChildren, uid } from '../dom.js';
import { session } from '../session.js';
import { visibilityChip } from '../visibility.js';
import { track } from './popups.js';

const TYPING = 'input, textarea, select, [contenteditable]';
const DEBOUNCE_MS = 200;
const MIN_CHARS = 2;
const MAX_ROWS = 4; // suggestion rows (sigils + teams); the "See all" row is always last and extra
const TEAM_ROWS = 2;

/** GET that a newer keystroke can abort (api.js has no signal). Errors reject; the caller decides. */
async function getJson(url, signal) {
  const response = await fetch(url, { signal });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

/** Up to MAX_ROWS suggestions: sigils (the scope the search page gives this visitor) and, signed in, up to 2 teams. */
async function lookup(q, signal) {
  const teams = session.enabled && session.user ? TEAM_ROWS : 0;
  const scope = session.enabled && !session.user ? 'explore' : 'all'; // guests only get global sigils (search.js allowedScopes)
  const [sigils, teamPage] = await Promise.all([
    getJson(`/api/search?${new URLSearchParams({ scope, q, per_page: MAX_ROWS })}`, signal),
    teams ? getJson(`/api/teams/search?${new URLSearchParams({ q, per_page: teams })}`, signal) : null,
  ]);
  const teamItems = teamPage?.items.slice(0, TEAM_ROWS) ?? [];
  return { sigils: sigils.items.slice(0, MAX_ROWS - teamItems.length), teams: teamItems };
}

/**
 * Wires the topbar search: Enter opens #/search?q=, "/" focuses it, Esc closes the suggestions then leaves it, the box mirrors the page's q.
 * Typing (2+ chars, 200ms debounce) shows up to 4 suggestions under it; the page search itself still runs only on Enter.
 */
export function initNavbarSearch() {
  const form = document.getElementById('nav-search');
  const input = document.getElementById('nav-search-input');
  const list = document.getElementById('nav-search-list');
  let options = []; // [{ el, href }] in display order
  let active = -1;
  let timer;
  let controller = null;

  const isOpen = () => !list.hidden;

  function abort() {
    controller?.abort();
    controller = null;
  }

  function close() {
    clearTimeout(timer);
    abort();
    list.hidden = true;
    input.setAttribute('aria-expanded', 'false');
    input.removeAttribute('aria-activedescendant');
    options = [];
    active = -1;
  }
  // Esc goes through the popup stack (popups.js); the input is a [role=combobox][aria-expanded=true] so its own Esc handler closes it
  const popup = { isOpen, close };

  function highlight(index) {
    active = index;
    options.forEach((o, i) => o.el.setAttribute('aria-selected', String(i === active)));
    if (active < 0) return input.removeAttribute('aria-activedescendant');
    input.setAttribute('aria-activedescendant', options[active].el.id);
    options[active].el.scrollIntoView({ block: 'nearest' });
  }

  function choose(href) {
    close();
    location.hash = href;
  }

  /** One selectable row. mousedown is prevented so the input keeps focus (blur would close the list before the click lands). */
  function optionRow(href, children, className) {
    const el = h('li', { id: uid('nav-opt'), role: 'option', 'aria-selected': 'false', class: className,
      onmousedown: (e) => e.preventDefault(), onclick: () => choose(href) }, children);
    options.push({ el, href });
    return el;
  }

  function show({ sigils, teams }, q) {
    options = [];
    const nodes = [];
    const group = (label) => nodes.push(h('li', { role: 'presentation', class: 'nav-suggest-group' }, label));
    if (sigils.length) {
      group('Sigils');
      sigils.forEach((s) => nodes.push(optionRow(`#/sigil/${encodeURIComponent(s.name)}`, [
        h('span', { class: 'nav-suggest-main nav-suggest-sigil' }, s.name),
        s.version && h('span', { class: 'chip muted' }, s.version),
        s.access && h('span', { class: `chip ${visibilityChip(s.access).tone}` }, visibilityChip(s.access).label),
      ], 'nav-suggest-row')));
    }
    if (teams.length) {
      group('Teams');
      teams.forEach((t) => nodes.push(optionRow(`#/teams/${t.id}`, [
        h('span', { class: 'nav-suggest-main' }, t.name),
        h('span', { class: 'chip muted' }, `${t.member_count} ${t.member_count === 1 ? 'member' : 'members'}`),
      ], 'nav-suggest-row')));
    }
    nodes.push(optionRow(`#/search?q=${encodeURIComponent(q)}`, `All results for “${q}”`, 'nav-suggest-all'));
    setChildren(list, nodes);
    list.hidden = false;
    input.setAttribute('aria-expanded', 'true');
    active = -1;
    track(popup);
  }

  async function refresh(q) {
    abort();
    controller = new AbortController();
    const { signal } = controller;
    try {
      const data = await lookup(q, signal);
      if (!signal.aborted) show(data, q);
    } catch {
      if (!signal.aborted) close(); // a failed lookup shows nothing; the Enter search still works
    }
  }

  function schedule() {
    clearTimeout(timer);
    const q = input.value.trim();
    if (q.length < MIN_CHARS) return close();
    timer = setTimeout(() => refresh(q), DEBOUNCE_MS);
  }

  input.addEventListener('input', schedule);
  input.addEventListener('blur', close);
  input.addEventListener('keydown', (event) => {
    if (event.isComposing) return;
    if (event.key === 'Escape') {
      if (isOpen()) return close(); // first Esc closes the suggestions, a second one leaves the field
      input.blur();
    } else if ((event.key === 'ArrowDown' || event.key === 'ArrowUp') && isOpen() && options.length) {
      event.preventDefault();
      const last = options.length - 1;
      if (active < 0) highlight(event.key === 'ArrowDown' ? 0 : last);
      else highlight((active + (event.key === 'ArrowDown' ? 1 : -1) + options.length) % options.length);
    } else if (event.key === 'Enter' && isOpen() && active >= 0) {
      event.preventDefault(); // open the highlighted row instead of submitting the search
      choose(options[active].href);
    }
  });

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    close();
    const q = input.value.trim();
    location.hash = q ? `#/search?q=${encodeURIComponent(q)}` : '#/search';
  });
  document.addEventListener('keydown', (event) => {
    if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey || event.target.closest?.(TYPING)) return;
    event.preventDefault();
    input.focus();
    input.select();
  });

  const sync = () => {
    close();
    const [path, query = ''] = location.hash.replace(/^#/, '').split('?');
    input.value = path === '/search' ? new URLSearchParams(query).get('q') ?? '' : '';
  };
  window.addEventListener('hashchange', sync);
  sync();
}
