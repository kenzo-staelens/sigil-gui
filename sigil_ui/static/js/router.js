const routes = [];
let current = null;
let currentHash = null;
let ignoreNext = false;

export function route(pattern, load) {
  const names = [];
  const source = pattern.replace(/:(\w+)/g, (_, name) => (names.push(name), '([^/]+)'));
  routes.push({ regex: new RegExp(`^${source}$`), names, load });
}

export const navigate = (hash) => { location.hash = hash; };

function match(path) {
  for (const { regex, names, load } of routes) {
    const found = regex.exec(path);
    if (found) {
      const params = Object.fromEntries(names.map((n, i) => [n, decodeURIComponent(found[i + 1])]));
      return { load, params };
    }
  }
  return null;
}

async function show(container) {
  const [hash, search = ''] = (location.hash.replace(/^#/, '') || '/').split('?'); // '#/search?q=x' -> path '/search', query {q: 'x'}
  if (current?.canLeave && !(await current.canLeave())) {
    ignoreNext = true;
    location.hash = currentHash; // stay where we were
    return;
  }
  current?.unmount?.();
  container.replaceChildren();
  currentHash = location.hash;
  const found = match(hash);
  const view = found ? await found.load() : null;
  current = view ? await view.mount(container, { ...found.params, query: Object.fromEntries(new URLSearchParams(search)) }) : null;
  if (!found) container.textContent = 'Page not found.';
  document.querySelectorAll('[data-nav]').forEach((a) => {
    const target = a.getAttribute('href');
    const active = target === `#${hash}` || (target.length > 2 && `#${hash}`.startsWith(`${target}/`)); // #/teams stays lit on #/teams/3
    active ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current');
  });
}

export function startRouter(container) {
  window.addEventListener('hashchange', () => {
    if (ignoreNext) { ignoreNext = false; return; }
    show(container);
  });
  window.addEventListener('beforeunload', (event) => {
    if (current?.isDirty?.()) event.preventDefault();
  });
  return show(container);
}
