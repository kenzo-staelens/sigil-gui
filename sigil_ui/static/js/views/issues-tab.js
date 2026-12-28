import { h, setChildren } from '../dom.js';
import { issueDetail } from '../components/issue-detail.js';
import { issueForm } from '../components/issue-form.js';
import { manageLabelsDialog } from '../components/issue-labels-dialog.js';
import { issueList } from '../components/issue-list.js';
import { isGuest, issuesApi } from '../issues-api.js';

/**
 * Per-sigil Issues panel, mounted into `container` (the tab panel). list <-> detail <-> new issue are in-panel
 * states; the URL is mirrored with history.replaceState (no hashchange, so the editor is not remounted).
 *   sigil: name; session: the `session` object; issue: number to open first (from ?issue=);
 *   onCounts({open, closed}): called whenever counts are known (tab badge).
 * Returns {unmount, show(number|null), refresh(), remirror()}.
 */
export function mountIssuesTab(container, { sigil, session, issue = null, onCounts = () => {}, mirrorUrl = true }) {
  const root = h('div', { class: 'issues-panel' });
  container.append(root);
  let current = null; // the active child ({destroy?})
  let listView = null;
  let shown = null; // issue number currently in the URL (null = list/new)
  const signedIn = Boolean(session?.user);

  const mirror = (number) => {
    shown = number;
    if (!mirrorUrl) return;
    const base = `#/sigil/${encodeURIComponent(sigil)}?tab=issues${number ? `&issue=${number}` : ''}`;
    history.replaceState(null, '', base);
  };
  const leave = () => { current?.destroy?.(); current = null; };
  const counts = () => issuesApi.counts(sigil).then(onCounts).catch(() => {});

  const manageLabels = async () => {
    await manageLabelsDialog(sigil);
    listView?.reloadLabels();
    listView?.refresh();
  };

  function showList() {
    leave();
    mirror(null);
    listView ??= issueList({
      load: async (params) => {
        const data = await issuesApi.list(sigil, { ...params, per_page: 20 });
        onCounts(data.counts);
        return data;
      },
      onOpen: (item) => showDetail(item.number),
      actions: newButton(),
      labelSource: () => issuesApi.labels(sigil),
      onManageLabels: signedIn ? manageLabels : null,
      signedIn,
    });
    setChildren(root, h('div', { class: 'issue-intro' }, h('h2', {}, 'Issues')), listView.element);
    listView.refresh();
  }

  const newButton = () => isGuest(session)
    ? h('a', { class: 'btn', href: '#/login' }, 'Sign in to open an issue')
    : h('button', { type: 'button', class: 'btn-primary', onclick: showNew }, 'New issue');

  function showNew() {
    leave();
    mirror(null);
    setChildren(root, issueForm({ sigil, onCancel: showList, onCreated: (detail) => { counts(); showDetail(detail.number); } }));
  }

  function showDetail(number) {
    leave();
    mirror(number);
    current = issueDetail({ sigil, number, session, onBack: showList, onChanged: counts,
      onDeleted: () => { counts(); showList(); } });
    setChildren(root, current.element);
  }

  issue ? showDetail(issue) : showList();
  counts();
  return {
    unmount: () => { leave(); root.remove(); },
    remirror: () => mirror(shown), // re-assert the URL when the tab becomes visible again
    show: (number) => (number ? showDetail(number) : showList()),
    refresh: () => { counts(); if (!current) listView?.refresh(); },
  };
}
