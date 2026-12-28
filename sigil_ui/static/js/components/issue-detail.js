import { h, setChildren, uid } from '../dom.js';
import { LIMITS, describeError, isGuest, issueHref, issuesApi } from '../issues-api.js';
import { avatar } from './avatar.js';
import { confirmDialog, formDialog } from './dialog.js';
import { icon } from './icons.js';
import { markdownEditor } from './issue-form.js';
import { ISSUE_STATES, issueView, labelChips, labelPill, stateChip } from './issue-labels.js';
import { when } from './issue-list.js';
import { dropdown } from './menu.js';
import { renderMarkdown } from './markdown.js';
import { track } from './popups.js';
import { suggestInput } from './suggest-input.js';
import { toastError } from './toast.js';

/** A small form around one editor ({element, input}); onSave(value) may throw, its message shows and the form stays open. */
function editForm(editor, { onSave, onCancel }) {
  const error = h('div', { class: 'error', role: 'alert' });
  const save = h('button', { type: 'submit', class: 'btn-primary' }, 'Save');
  const form = h('form', { class: 'issue-edit',
    onkeydown: (event) => { if (event.key === 'Escape') onCancel(); },
    onsubmit: async (event) => {
      event.preventDefault();
      save.disabled = true;
      error.textContent = '';
      try { await onSave(editor.input.value); } catch (e) { error.textContent = e.message; save.disabled = false; }
    } },
  editor.element, error, h('div', { class: 'dialog-actions' }, h('button', { type: 'button', onclick: onCancel }, 'Cancel'), save));
  queueMicrotask(() => editor.input.focus());
  return form;
}

/** A timeline event (a state change): muted line, no box, not editable. */
const timelineEvent = ({ author, kind, resolution, created }) => {
  const view = issueView(kind, resolution);
  return h('div', { class: 'issue-event muted' }, icon(view.icon, { size: 14 }),
    h('strong', {}, author), ` ${view.verb} `, when(created));
};

const commentBox = ({ author, verb, created, edited, actions, body, extra = '' }) =>
  h('article', { class: `issue-comment ${extra}` },
    h('header', { class: 'issue-comment-head' },
      h('strong', {}, author), h('span', { class: 'muted' }, ` ${verb} `, when(created), edited && ' · edited'),
      h('span', { class: 'issue-comment-actions' }, actions)),
    h('div', { class: 'issue-comment-body' }, body));

/**
 * One issue: title, body, labels, assignees, comment thread, composer.
 * onBack() returns to the list; onChanged(detail) fires after every successful change (counts may have moved);
 * onDeleted() after the issue is deleted (the host returns to the list).
 */
export function issueDetail({ sigil, number, session, onBack, onChanged = () => {}, onDeleted = () => {} }) {
  let data = null;
  let editing = null; // {kind: 'title'|'body'|'comment', id?}
  let alive = true;
  let catalogue = null; // label rows of the sigil ({name, can_edit, ...}), loaded the first time the label menu opens
  let refocus = null; // selector in the sidebar to focus after the next render: a change rebuilds the controls
  let assigning = false; // the assignee panel (remove, add) is open under the Assignees heading
  const back = h('p', { class: 'issue-back' }, h('button', { type: 'button', class: 'btn-quiet', onclick: onBack, 'aria-label': 'Back to issues' }, '← Issues'));
  const head = h('div', { class: 'issue-head' });
  const side = h('aside', { class: 'issue-side', 'aria-label': 'Issue details' });
  const thread = h('div', { class: 'issue-thread' });
  const composerSlot = h('div', { class: 'issue-composer-slot' });
  const dangerSlot = h('div', { class: 'issue-side-danger' }); // last item of the sidebar, under its sections
  const element = h('div', { class: 'issue-detail' }, back, head, side, thread, composerSlot);

  const apply = (detail) => { data = detail; editing = null; render(); onChanged(detail); };
  const edit = (kind, id) => () => { editing = { kind, id }; render(); };
  const cancel = () => { editing = null; render(); };
  /** Save helper for inline forms: failures become the form's inline error. */
  const save = (call) => async (value) => {
    try { apply(await call(value)); } catch (e) { throw new Error(describeError(e)); }
  };
  const run = async (call) => { try { apply(await call()); } catch (e) { refocus = null; toastError(new Error(describeError(e))); } };
  const small = (label, onclick, cls = '') => h('button', { type: 'button', class: `btn-quiet ${cls}`, onclick }, label);

  // ---- composer: created once so a half-written comment survives re-renders ----
  const editor = markdownEditor({ id: 'issue-new-comment', maxLength: LIMITS.comment, rows: 4, label: 'Write a comment', sigil });
  const text = editor.input;
  const composerError = h('div', { class: 'error', role: 'alert' });
  // the state buttons: an open issue shows Close issue and Close as resolved, a closed one Reopen issue; never both kinds
  const closeBtn = h('button', { type: 'button', onclick: () => submitComment({ state: 'closed' }) });
  const resolvedBtn = h('button', { type: 'button', class: 'issue-resolve', onclick: () => submitComment({ state: 'closed', resolution: 'resolved' }) });
  const reopenBtn = h('button', { type: 'button', onclick: () => submitComment({ state: 'open' }) });
  const commentBtn = h('button', { type: 'submit', class: 'btn-primary' }, 'Comment');
  const composer = h('form', { class: 'issue-composer panel panel-body', onsubmit: async (event) => {
    event.preventDefault();
    if (!text.value.trim()) { composerError.textContent = 'Write a comment first.'; return; }
    await submitComment(null);
  } }, h('h3', {}, 'Add a comment'), editor.element, composerError,
  h('div', { class: 'dialog-actions' }, closeBtn, resolvedBtn, reopenBtn, commentBtn));
  const signIn = h('p', { class: 'muted' }, h('a', { href: '#/login' }, 'Sign in'), ' to comment.');

  /** Posts the comment (if any), then applies `change` (a PATCH body such as {state}; null: comment only). */
  async function submitComment(change) {
    composerError.textContent = '';
    setComposerBusy(true);
    try {
      if (text.value.trim()) { data = await issuesApi.comment(sigil, number, text.value); text.value = ''; editor.reset(); }
      if (change) data = await issuesApi.update(sigil, number, change);
      apply(data);
    } catch (e) {
      composerError.textContent = describeError(e);
      render(); // a comment may already have gone through
    } finally {
      setComposerBusy(false);
    }
  }
  const setComposerBusy = (on) => { for (const b of [reopenBtn, closeBtn, resolvedBtn, commentBtn]) b.disabled = on; };
  text.addEventListener('input', syncComposer);

  function syncComposer() {
    const p = data.permissions;
    const suffix = text.value.trim() ? ' with comment' : ' issue';
    const closed = data.state === 'closed';
    closeBtn.hidden = resolvedBtn.hidden = !p.state || closed;
    reopenBtn.hidden = !p.state || !closed;
    closeBtn.textContent = `${ISSUE_STATES.closed.action}${suffix}`;
    setChildren(resolvedBtn, icon('check', { size: 14 }), `Resolve${suffix}`);
    reopenBtn.textContent = `${ISSUE_STATES.open.action}${suffix}`;
    composer.hidden = !p.comment;
    signIn.hidden = p.comment || !isGuest(session);
  }

  async function removeIssue() {
    const sure = await confirmDialog('The issue and its comments will be deleted for good.',
      { title: 'Delete issue?', confirmLabel: 'Delete', danger: true });
    if (!sure) return;
    try {
      await issuesApi.remove(sigil, number);
      alive = false;
      onDeleted();
    } catch (e) {
      toastError(new Error(describeError(e)));
    }
  }

  // ---- labels: a checkbox menu over the sigil's catalogue; the change is saved when the menu closes ----
  function labelMenu() {
    const selected = new Set(data.labels);
    const list = h('div', { class: 'label-picker' }, h('p', { class: 'muted menu-note' }, 'Loading labels…'));
    const menu = dropdown({ label: 'Edit labels', title: 'Edit labels', summaryClass: 'btn-quiet btn-icon issue-labels-edit',
      summaryContent: icon('gear', { size: 14 }), items: [list] });
    // new label: name it, add it to the catalogue (empty colour and description), then select it; the menu's close saves the issue
    let creating = false; // Create label… closes the menu on the same click: the close must not save, createLabel does
    async function createLabel() {
      creating = true; // set before the document click closes the menu (the button's own handler runs first)
      try {
        const answer = await formDialog({ title: 'Create label', submitLabel: 'Create', fields: [{
          key: 'name', label: 'Label name',
          validate: (v) => (!v.trim() ? 'Give the label a name.' : v.trim().length > LIMITS.label ? `At most ${LIMITS.label} characters.` : ''),
        }] });
        if (!answer) return;
        try {
          await issuesApi.saveLabel(sigil, answer.name, {});
          catalogue = [...(catalogue ?? []), { name: answer.name, can_edit: true }]; // the save above proved the right
          selected.add(answer.name);
          refocus = 'summary.issue-labels-edit';
          await run(() => issuesApi.update(sigil, number, { labels: [...selected].sort() }));
        } catch (e) {
          toastError(new Error(describeError(e)));
        }
      } finally {
        creating = false;
      }
    }
    const paint = () => {
      const names = [...new Set([...(catalogue ?? []).map((l) => l.name), ...data.labels])].sort();
      // creating a label needs label write rights: any catalogue row says can_edit; an empty catalogue falls back to the issue's edit right
      const canEdit = catalogue?.length ? catalogue.some((l) => l.can_edit) : data.permissions.edit;
      setChildren(list, names.length
        ? names.map((name) => {
          const box = h('input', { type: 'checkbox', 'aria-label': name, checked: selected.has(name), onchange: (event) => {
            if (event.target.checked) selected.add(name); else selected.delete(name);
          } });
          // the whole row toggles, not only the pill's own box: forward clicks on empty space ourselves
          return h('div', { class: 'menu-check', tabindex: -1, /* focusable: a mousedown on it must not move focus out of the menu (menu.js focusin closes it) */ onclick: (event) => { if (event.target !== box) box.click(); } },
            box, labelPill(name, data.label_colors));
        })
        : h('p', { class: 'muted menu-note' }, 'No labels yet.'),
      canEdit && h('button', { type: 'button', class: 'menu-item menu-item-inline', onclick: createLabel }, icon('plus', { size: 14 }), 'Create label…'));
    };
    menu.addEventListener('toggle', async () => {
      if (menu.open) {
        if (!catalogue) {
          try { catalogue = await issuesApi.labels(sigil); } catch (e) { catalogue = []; toastError(new Error(describeError(e))); }
        }
        return paint();
      }
      if (creating) return;
      const next = [...selected].sort();
      if (next.join('\n') === [...data.labels].sort().join('\n')) return;
      refocus = 'summary.issue-labels-edit'; // the menu is rebuilt by the render
      await run(() => issuesApi.update(sigil, number, { labels: next }));
    });
    return menu;
  }

  // ---- assignees: rows of avatar and name; the gear opens a panel with remove buttons and a combobox of users
  // who can view the sigil and are not assigned yet (suggestion-only) ----
  function setAssigning(on) {
    assigning = on;
    if (on) track(assignPopup);
    refocus = on ? '.assign-picker input' : '.issue-assignees-edit';
    render();
  }
  const assignPopup = { isOpen: () => assigning, close: () => setAssigning(false) }; // Esc closes the panel, popups.js

  function assignPicker(names) {
    const picker = suggestInput({ id: uid('issue-assignee'), label: 'Add assignee', placeholder: 'Add assignee', minChars: 0,
      lookup: async (q) => (await issuesApi.assignable(sigil, q.trim())).filter((u) => !names.includes(u)),
      onPick: (user) => {
        assigning = false;
        refocus = '.issue-assignees-edit';
        run(() => issuesApi.update(sigil, number, { assignees: [...names, user] }));
      } });
    return h('span', { class: 'assign-picker' }, picker.element);
  }

  function assigneesSection() {
    const p = data.permissions;
    const names = data.assignees ?? [];
    if (!names.length && !p.state) return null;
    const remove = (name) => h('button', { type: 'button', class: 'btn-quiet btn-icon', 'aria-label': `Remove ${name}`,
      onclick: () => {
        refocus = '.assign-picker input';
        run(() => issuesApi.update(sigil, number, { assignees: names.filter((n) => n !== name) }));
      } }, icon('x', { size: 12 }));
    const row = (name, action) => h('li', {}, avatar(name, 20), h('span', { class: 'issue-person-name' }, name), action);
    const body = assigning && p.state
      ? h('div', { class: 'issue-assign-edit' },
        names.length > 0 && h('ul', { class: 'issue-people' }, names.map((name) => row(name, remove(name)))),
        names.length < LIMITS.assignees && assignPicker(names))
      : names.length ? h('ul', { class: 'issue-people' }, names.map((name) => row(name))) : h('span', { class: 'muted' }, 'None');
    return sideSection('Assignees', body, p.state && h('button', { type: 'button', class: 'btn-quiet btn-icon issue-assignees-edit',
      'aria-label': 'Edit assignees', title: 'Edit assignees', 'aria-expanded': String(assigning),
      onclick: () => setAssigning(!assigning) }, icon('gear', { size: 14 })));
  }

  // ---- render ----
  function titleBlock() {
    const p = data.permissions;
    if (editing?.kind === 'title') {
      const input = h('input', { type: 'text', value: data.title, maxLength: LIMITS.title, required: true, 'aria-label': 'Issue title' });
      return editForm({ element: input, input }, { onSave: save((v) => issuesApi.update(sigil, number, { title: v.trim() })), onCancel: cancel });
    }
    return h('div', { class: 'issue-titlebar' },
      h('h2', { id: 'issue-heading', tabIndex: -1 }, data.title, ' ', h('span', { class: 'mono muted issue-number' }, `#${data.number}`)),
      p.edit && small('Edit title', edit('title')));
  }

  function labelsSection() {
    if (!data.labels.length && !data.permissions.state) return null; // no labels and no way to add one: no section
    return sideSection('Labels',
      data.labels.length ? h('div', { class: 'issue-labels' }, labelChips(data.labels, { colors: data.label_colors })) : h('span', { class: 'muted' }, 'None'),
      data.permissions.state && labelMenu());
  }

  /** A sidebar section: muted heading with an optional icon action at its right, the body below. No body, no section. */
  const sideSection = (title, body, action = false) => body && h('section', { class: 'issue-side-section' },
    h('div', { class: 'issue-side-head' }, h('h3', {}, title), action), body);

  function bodyBox() {
    const p = data.permissions;
    if (editing?.kind === 'body') {
      const ed = markdownEditor({ id: 'issue-body-edit', value: data.body ?? '', maxLength: LIMITS.body, rows: 10, label: 'Description', sigil });
      return h('div', { class: 'issue-comment' }, editForm(ed,
        { onSave: save((v) => issuesApi.update(sigil, number, { body: v })), onCancel: cancel }));
    }
    return commentBox({ author: data.author, verb: 'opened this issue', created: data.created, extra: 'issue-body',
      actions: p.edit && small('Edit', edit('body')),
      body: data.body?.trim() ? renderMarkdown(data.body, { sigil }) : null });
  }

  function commentView(c) {
    if (c.kind !== 'comment') return timelineEvent(c);
    if (editing?.kind === 'comment' && editing.id === c.id) {
      const ed = markdownEditor({ id: `issue-c-${c.id}`, value: c.body, maxLength: LIMITS.comment, rows: 5, label: 'Edit comment', sigil });
      return h('div', { class: 'issue-comment' }, editForm(ed,
        { onSave: save((v) => issuesApi.editComment(sigil, number, c.id, v)), onCancel: cancel }));
    }
    return commentBox({ author: c.author, verb: 'commented', created: c.created, edited: c.updated && c.updated !== c.created,
      actions: [c.can_edit && small('Edit', edit('comment', c.id)),
        c.can_delete && small('Delete', () => removeComment(c), 'btn-danger')],
      body: renderMarkdown(c.body, { sigil }) });
  }

  async function removeComment(c) {
    if (await confirmDialog('This comment will be deleted for good.', { title: 'Delete comment?', confirmLabel: 'Delete', danger: true })) {
      run(() => issuesApi.deleteComment(sigil, number, c.id));
    }
  }

  function render() {
    if (!alive) return;
    setChildren(head, titleBlock(),
      h('div', { class: 'issue-meta' }, stateChip(data.state, data.resolution),
        h('span', { class: 'muted' }, `${data.author} opened this issue `, when(data.created))));
    setChildren(dangerSlot, data.permissions.delete && small('Delete issue', removeIssue, 'btn-danger'));
    setChildren(side, assigneesSection(), labelsSection(), dangerSlot);
    setChildren(thread, bodyBox(), data.comments.map(commentView));
    syncComposer();
    if (refocus) {
      side.querySelector(refocus)?.focus();
      refocus = null;
    }
  }

  composer.hidden = signIn.hidden = true; // until the issue and its permissions are loaded
  setChildren(composerSlot, composer, signIn);
  setChildren(head, h('p', { class: 'muted' }, 'Loading…'));
  issuesApi.get(sigil, number).then((detail) => {
    if (!alive) return;
    data = detail;
    render();
    document.getElementById('issue-heading')?.focus();
  }).catch((e) => {
    if (!alive) return;
    setChildren(composerSlot);
    setChildren(head, h('div', { class: 'banner banner-error', role: 'alert' }, describeError(e)));
  });
  return { element, destroy: () => { alive = false; }, href: issueHref(sigil, number) };
}
