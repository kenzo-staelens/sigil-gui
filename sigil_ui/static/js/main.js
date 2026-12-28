import { getSchema } from './schema.js';
import { route, startRouter } from './router.js';
import { renderAccount } from './components/account.js';
import { toastError } from './components/toast.js';
import { loadPreferences } from './preferences.js';
import { loadSession } from './session.js';
import { initNavbarSearch } from './components/navbar-search.js';
import { initShortcuts } from './components/shortcuts.js';

route('/', () => import('./views/repository.js'));
route('/search', () => import('./views/search.js'));
route('/explore', async () => ({ mount: () => { location.replace('#/search'); return {}; } })); // old Explore links
route('/login', () => import('./views/login.js'));
route('/login/register', () => import('./views/login.js'));
route('/reset', () => import('./views/reset.js'));
route('/account', () => import('./views/account.js'));
route('/account/:tab', () => import('./views/account.js')); // old tab links still land on the profile
route('/teams', () => import('./views/teams.js'));
route('/teams/:id', () => import('./views/teams.js'));
route('/admin', () => import('./views/admin.js'));
route('/issues', () => import('./views/issues.js'));
route('/notifications', () => import('./views/notifications.js'));
route('/graph', () => import('./views/graph.js'));
route('/sigil/:name', () => import('./views/sigil/index.js'));

async function showVersions() {
  const { meta } = await getSchema();
  document.getElementById('brand').title = `sigil ${meta.sigil} · python ${meta.python}`; // exposed as the link's description too
}

initNavbarSearch();
initShortcuts();
// the session decides what every view shows, so it loads before the first route
loadSession().catch(() => {}).then(() => loadPreferences().catch(() => {})).then(renderAccount).then(() => startRouter(document.getElementById('app'))).catch(toastError);
showVersions().catch(() => {});
