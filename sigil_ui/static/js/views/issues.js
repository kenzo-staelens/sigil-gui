import { h, setChildren } from '../dom.js';
import { ISSUE_STATES } from '../components/issue-labels.js';
import { issueList } from '../components/issue-list.js';
import { issuesApi, issuesEnabled, isGuest } from '../issues-api.js';
import { session } from '../session.js';

// 'assigned' is all-visible narrowed to assignee=me; the API has no scope for it
const SCOPES = [['all-visible', 'All visible'], ['mine', 'Opened by me'], ['assigned', 'Assigned to me']];

/** Global page #/issues?scope=&state=&q=&label=&page= . State lives in the URL (replaceState, so Back is not polluted). */
export function mount(container, { query = {} } = {}) {
  if (!issuesEnabled(session)) {
    setChildren(container, h('div', { class: 'page' }, h('div', { class: 'empty' }, h('strong', {}, 'Issues are not enabled on this server.'))));
    return {};
  }
  const guest = isGuest(session);
  const scope = { value: !guest && ['mine', 'assigned'].includes(query.scope) ? query.scope : 'all-visible' };
  const scopeBar = h('div', { class: 'issue-scope', role: 'group', 'aria-label': 'Scope', hidden: guest });
  let list = null;

  const mirror = (state) => {
    const params = new URLSearchParams({ scope: scope.value, state: state.state, q: state.q, label: state.label, page: state.page });
    for (const [key, value] of [...params]) if (!value || (key === 'page' && value === '1') || (key === 'scope' && value === 'all-visible')) params.delete(key);
    history.replaceState(null, '', `#/issues${params.size ? `?${params}` : ''}`);
  };
  const drawScope = () => setChildren(scopeBar, SCOPES.map(([id, label]) =>
    h('button', { type: 'button', class: 'issue-toggle', 'aria-pressed': String(scope.value === id), onclick: () => {
      scope.value = id;
      drawScope();
      list.refresh();
    } }, label)));

  list = issueList({
    state: { state: Object.hasOwn(ISSUE_STATES, query.state) ? query.state : 'open', q: query.q ?? '', label: query.label ?? '', page: Number(query.page) || 1 },
    showSigil: true,
    assigneeFilter: false,
    leading: guest ? null : scopeBar,
    load: (params) => issuesApi.all({ ...params, scope: scope.value === 'assigned' ? 'all-visible' : scope.value,
      assignee: scope.value === 'assigned' ? 'me' : '', per_page: 20 }),
    onChange: mirror,
  });
  drawScope();
  setChildren(container, h('div', { class: 'page page-wide' },
    h('div', { class: 'page-head' }, h('div', {}, h('h1', {}, 'Issues'),
      guest && h('p', { class: 'lede' }, 'Sign in to open issues.'))),
    list.element));
  list.refresh();
  return {};
}
