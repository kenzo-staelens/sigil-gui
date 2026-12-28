import { h, setChildren } from '../dom.js';
import { describeError, issueHref } from '../issues-api.js';
import { avatar } from './avatar.js';
import { findForm, pager } from './find-form.js';
import { plural, when } from './format.js';
import { icon } from './icons.js';
import { labelChips } from './issue-labels.js';
import { dropdown, menuItem, menuSeparator } from './menu.js';

export { when };

/** One row, one line of title plus one muted meta line. The state icon is the only state signal (no pill). */
function issueRow(item, { showSigil, onOpen, onLabel }) {
  const href = issueHref(item.sigil, item.number);
  const open = item.state === 'open';
  const link = h('a', { href, class: 'issue-title', onclick: onOpen && ((event) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.button) return; // keep "open in new tab"
    event.preventDefault();
    onOpen(item);
  }) }, item.title);
  return h('li', { class: 'issue-row' },
    h('span', { class: `issue-state-icon issue-state-${item.state}`, role: 'img', 'aria-label': open ? 'Open' : 'Closed' },
      icon(open ? 'issue-open' : 'issue-closed')),
    h('div', { class: 'issue-row-main' },
      h('div', { class: 'issue-row-title' }, link, labelChips(item.labels, { colors: item.label_colors, onPick: onLabel })),
      h('div', { class: 'issue-row-meta muted' },
        showSigil && [h('a', { href: `#/sigil/${encodeURIComponent(item.sigil)}` }, item.sigil), ' / '],
        h('span', { class: 'mono' }, `#${item.number}`), ' opened ', when(item.created), ` by ${item.author}`)),
    h('div', { class: 'issue-row-side' },
      item.assignees?.length > 0 && h('span', { class: 'issue-assignees', title: `Assigned to ${item.assignees.join(', ')}` },
        item.assignees.slice(0, 3).map((name) => avatar(name, 16))),
      item.comments > 0 && h('span', { class: 'issue-comments muted' },
        icon('comment', { size: 14 }), String(item.comments))));
}

/**
 * Paged, searchable list of issues. `load(params)` returns the API page.
 *   state: {state:'open'|'closed', q, label, assignee, page}; onChange(state) lets the host mirror it in the URL.
 *   labelSource(): resolves the sigil's label catalogue [{name, count_open}]; omit it for a cross-sigil list.
 *   onManageLabels(): adds "Manage labels…" to the label menu when a catalogue row says can_edit (list rows carry no
 *   permissions, so an empty catalogue shows no item). reloadLabels() drops the cached catalogue.
 *   assigneeFilter: false hides the assignee menu; signedIn enables "Assigned to me".
 *   leading: an element placed before the state toggle (the global page's scope toggle).
 * Search is explicit (design doc 5.3): the box submits on Enter / Find.
 */
export function issueList({ load, state, showSigil = false, onOpen, onChange = () => {}, actions = null,
  leading = null, labelSource = null, onManageLabels = null, assigneeFilter = true, signedIn = false }) {
  const view = { state: 'open', q: '', label: '', assignee: '', page: 1, ...state };
  let ticket = 0;
  let labelCache = null;
  const toggle = h('div', { class: 'issue-toggle-group', role: 'group', 'aria-label': 'Issue state' });
  const summary = h('p', { class: 'muted result-count', 'aria-live': 'polite' });
  const body = h('div');
  const search = findForm({ label: 'Search issues', placeholder: 'Search issues', value: view.q,
    onFind: (q) => { view.q = q; view.page = 1; refresh(); } });
  const labelMenu = labelSource ? dropdown({ label: 'Filter by label', summaryContent: '', items: [] }) : null;
  const assigneeMenu = assigneeFilter ? dropdown({ label: 'Filter by assignee', summaryContent: '', items: [
    menuItem('Anyone', null, { onclick: () => setAssignee('') }),
    signedIn && menuItem('Assigned to me', null, { onclick: () => setAssignee('me') }),
  ] }) : null;
  const element = h('div', { class: 'issue-list-wrap' },
    h('div', { class: 'issue-bar' },
      leading, leading && h('span', { class: 'issue-bar-sep', 'aria-hidden': 'true' }),
      toggle,
      h('div', { class: 'issue-bar-tools' }, search.element, labelMenu, assigneeMenu, actions)),
    summary, body);

  const setLabel = (name) => { view.label = name; view.page = 1; refresh(); };
  const setAssignee = (who) => { view.assignee = who; view.page = 1; refresh(); };
  const setState = (next) => { if (next !== view.state) { view.state = next; view.page = 1; refresh(); } };

  // the label catalogue is fetched when the menu first opens; "Manage labels" goes through the host
  labelMenu?.addEventListener('toggle', async () => {
    if (!labelMenu.open) return;
    labelCache ??= await labelSource().catch(() => []);
    setChildren(labelMenu.querySelector('.menu-list'), [
      menuItem('All labels', null, { onclick: () => setLabel('') }),
      labelCache.length ? [menuSeparator(), labelCache.map((l) => menuItem(l.name, `${l.count_open} open`, { onclick: () => setLabel(l.name) }))]
        : h('p', { class: 'muted menu-note' }, 'No labels yet.'),
      onManageLabels && labelCache.some((l) => l.can_edit) && [menuSeparator(), menuItem('Manage labels…', null, { onclick: onManageLabels })],
    ]);
  });

  const drawToggle = (counts) => setChildren(toggle, ['open', 'closed'].map((s) => {
    const name = s === 'open' ? 'Open' : 'Closed';
    return h('button', { type: 'button', class: `issue-toggle issue-toggle-${s}`, 'aria-pressed': String(view.state === s), onclick: () => setState(s) },
      icon(s === 'open' ? 'issue-open' : 'issue-closed'), ` ${name} `, h('span', { class: 'issue-toggle-count' }, counts ? String(counts[s]) : ''));
  }));

  const drawFilters = () => {
    if (labelMenu) setChildren(labelMenu.querySelector('summary'), icon('tag', { size: 14 }), view.label ? `Label: ${view.label}` : 'Label');
    if (assigneeMenu) setChildren(assigneeMenu.querySelector('summary'), icon('person', { size: 14 }), view.assignee === 'me' ? 'Assigned to me' : 'Assignee');
  };

  async function refresh() {
    const mine = ++ticket;
    onChange({ ...view });
    drawToggle(null);
    drawFilters();
    setChildren(body, h('p', { class: 'muted' }, 'Loading…'));
    let data;
    try {
      data = await load({ state: view.state, q: view.q, label: view.label, assignee: view.assignee, page: view.page });
    } catch (error) {
      if (mine !== ticket) return;
      setChildren(body, h('div', { class: 'banner banner-error', role: 'alert' }, describeError(error), ' ',
        h('button', { type: 'button', onclick: refresh }, 'Try again')));
      summary.textContent = '';
      return;
    }
    if (mine !== ticket) return; // a newer request owns the screen
    drawToggle(data.counts);
    summary.textContent = view.q ? `${plural(data.total, 'result')} for “${view.q}”` : '';
    if (!data.items.length) {
      const filtered = view.q || view.label || view.assignee;
      setChildren(body, h('div', { class: 'empty empty-compact' },
        h('strong', {}, filtered ? 'No issues match.' : `No ${view.state} issues.`)));
      return;
    }
    setChildren(body,
      h('ul', { class: 'issue-list' }, data.items.map((item) => issueRow(item, { showSigil, onOpen, onLabel: setLabel }))),
      pager(data.page, data.pages, (page) => { view.page = page; refresh(); }));
  }
  return { element, refresh, onShow: refresh, reloadLabels: () => { labelCache = null; } };
}
