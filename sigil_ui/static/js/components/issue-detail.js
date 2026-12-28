import { h, setChildren } from '../dom.js';
import { LIMITS, describeError, isGuest, issueHref, issuesApi } from '../issues-api.js';
import { avatar } from './avatar.js';
import { confirmDialog, formDialog } from './dialog.js';
import { icon } from './icons.js';
import { markdownEditor } from './issue-form.js';
import { labelChips, labelPill, stateChip } from './issue-labels.js';
import { when } from './issue-list.js';
import { dropdown } from './menu.js';
import { renderMarkdown } from './markdown.js';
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

const commentBox = ({ author, verb, created, edited, actions, body, extra = '' }) =>
  h('article', { class: `issue-comment ${extra}` },
    h('header', { class: 'issue-comment-head' },
      h('strong', {}, author), h('span', { class: 'muted' }, ` ${verb} `, when(created), edited && ' · edited'),
      h('span', { class: 'issue-comment-actions' }, actions)),
    h('div', { class: 'issue-comment-body' }, body));

const ASSIGNEE_SUGGEST_MS = 200; // debounce for the assignee search

/**
 * One issue: title, body, labels, assignees, comment thread, composer.
 * onBack() returns to the list; onChanged(detail) fires after every successful change (counts may have moved);
 * onDeleted() after the issue is deleted (the host returns to the list).
 */
export function issueDetail({ sigil, number, session, onBack, onChanged = () => {}, onDeleted = () => {} }) {
  let data = null;
  let editing = null; // {kind: 'title'|'body'|'comment', id?}
  let alive = true;
  let catalogue = null; // label names of the sigil, loaded the first time the label menu opens
  const back = h('p', { class: 'issue-back' }, h('button', { type: 'button', class: 'btn-quiet', onclick: onBack, 'aria-label': 'Back to issues' }, '← Issues'));
  const head = h('div', { class: 'issue-head' });
  const side = h('aside', { class: 'issue-side', 'aria-label': 'Issue details' });
  const thread = h('div', { class: 'issue-thread' });
  const composerSlot = h('div', { class: 'issue-composer-slot' });
  const element = h('div', { class: 'issue-detail' }, back, head, side, thread, composerSlot);

  const apply = (detail) => { data = detail; editing = null; render(); onChanged(detail); };
  const edit = (kind, id) => () => { editing = { kind, id }; render(); };
  const cancel = () => { editing = null; render(); };
  /** Save helper for inline forms: failures become the form's inline error. */
  const save = (call) => async (value) => {
    try { apply(await call(value)); } catch (e) { throw new Error(describeError(e)); }
  };
  const run = async (call) => { try { apply(await call()); } catch (e) { toastError(new Error(describeError(e))); } };
  const small = (label, onclick, cls = '') => h('button', { type: 'button', class: `btn-quiet ${cls}`, onclick }, label);

  // ---- composer: created once so a half-written comment survives re-renders ----
  const editor = markdownEditor({ id: 'issue-new-comment', maxLength: LIMITS.comment, rows: 4, label: 'Write a comment', sigil });
  const text = editor.input;
  const composerError = h('div', { class: 'error', role: 'alert' });
  const stateBtn = h('button', { type: 'button' });
  const commentBtn = h('button', { type: 'submit', class: 'btn-primary' }, 'Comment');
  const composer = h('form', { class: 'issue-composer panel panel-body', onsubmit: async (event) => {
    event.preventDefault();
    if (!text.value.trim()) { composerError.textContent = 'Write a comment first.'; return; }
    await submitComment(false);
  } }, h('h3', {}, 'Add a comment'), editor.element, composerError,
  h('div', { class: 'dialog-actions' }, stateBtn, commentBtn));
  const signIn = h('p', { class: 'muted' }, h('a', { href: '#/login' }, 'Sign in'), ' to comment.');

  async function submitComment(toggle) {
    composerError.textContent = '';
    commentBtn.disabled = stateBtn.disabled = true;
    try {
      if (text.value.trim()) { data = await issuesApi.comment(sigil, number, text.value); text.value = ''; editor.reset(); }
      if (toggle) data = await issuesApi.update(sigil, number, { state: data.state === 'open' ? 'closed' : 'open' });
      apply(data);
    } catch (e) {
      composerError.textContent = describeError(e);
      render(); // a comment may already have gone through
    } finally {
      commentBtn.disabled = stateBtn.disabled = false;
    }
  }
  stateBtn.addEventListener('click', () => submitComment(true));
  text.addEventListener('input', syncComposer);

  function syncComposer() {
    const p = data.permissions;
    const verb = data.state === 'open' ? 'Close' : 'Reopen';
    stateBtn.hidden = !p.state;
    stateBtn.textContent = text.value.trim() ? `${verb} with comment` : `${verb} issue`;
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
    const menu = dropdown({ label: 'Edit labels', summaryContent: [icon('pencil', { size: 14 }), 'Edit'], items: [list] });
    // new label: name it, add it to the catalogue (empty colour and description), then select it; the menu's close saves the issue
    async function createLabel() {
      const answer = await formDialog({ title: 'Create label', submitLabel: 'Create', fields: [{
        key: 'name', label: 'Label name',
        validate: (v) => (!v.trim() ? 'Give the label a name.' : v.trim().length > LIMITS.label ? `At most ${LIMITS.label} characters.` : ''),
      }] });
      if (!answer) return;
      try {
        await issuesApi.saveLabel(sigil, answer.name, {});
        catalogue = [...(catalogue ?? []), answer.name];
        selected.add(answer.name);
        await run(() => issuesApi.update(sigil, number, { labels: [...selected].sort() }));
      } catch (e) {
        toastError(new Error(describeError(e)));
      }
    }
    const paint = () => {
      const names = [...new Set([...(catalogue ?? []), ...data.labels])].sort();
      setChildren(list, names.length
        ? names.map((name) => h('label', { class: 'menu-check' },
          h('input', { type: 'checkbox', checked: selected.has(name), onchange: (event) => {
            if (event.target.checked) selected.add(name); else selected.delete(name);
          } }), labelPill(name, data.label_colors)))
        : h('p', { class: 'muted menu-note' }, 'No labels yet.'),
      h('button', { type: 'button', class: 'menu-item', onclick: createLabel }, icon('plus', { size: 14 }), 'Create label…'));
    };
    menu.addEventListener('toggle', async () => {
      if (menu.open) {
        if (!catalogue) {
          try { catalogue = (await issuesApi.labels(sigil)).map((l) => l.name); } catch (e) { catalogue = []; toastError(new Error(describeError(e))); }
        }
        return paint();
      }
      const next = [...selected].sort();
      if (next.join('\n') === [...data.labels].sort().join('\n')) return;
      await run(() => issuesApi.update(sigil, number, { labels: next }));
    });
    return menu;
  }

  // ---- assignees: chips with x, and a search box (users who can view the sigil) ----
  function assignPicker(names) {
    const input = h('input', { type: 'text', placeholder: 'Add assignee', 'aria-label': 'Add assignee', autocomplete: 'off' });
    const suggest = h('ul', { class: 'assign-suggest', hidden: true });
    const add = (user) => {
      const name = user.trim();
      if (name && !names.includes(name)) run(() => issuesApi.update(sigil, number, { assignees: [...names, name] }));
    };
    let timer = 0;
    let ticket = 0;
    async function suggestFor(q) {
      const mine = ++ticket;
      let users = [];
      try { users = await issuesApi.assignable(sigil, q.trim()); } catch { users = []; }
      if (mine !== ticket) return;
      const options = users.filter((u) => !names.includes(u));
      setChildren(suggest, options.map((u) => h('li', {}, h('button', { type: 'button', onclick: () => add(u) }, avatar(u, 16), u))));
      suggest.hidden = !options.length;
    }
    input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => suggestFor(input.value), ASSIGNEE_SUGGEST_MS); });
    input.addEventListener('keydown', (event) => { if (event.key === 'Enter') { event.preventDefault(); add(input.value); } });
    return h('span', { class: 'assign-picker' }, input, suggest);
  }

  function assigneesBlock() {
    const p = data.permissions;
    const names = data.assignees ?? [];
    if (!names.length && !p.state) return null;
    const chip = (name) => h('span', { class: 'assignee-chip' }, avatar(name, 16), name,
      p.state && h('button', { type: 'button', class: 'btn-quiet btn-icon', 'aria-label': `Remove ${name}`,
        onclick: () => run(() => issuesApi.update(sigil, number, { assignees: names.filter((n) => n !== name) })) }, icon('x', { size: 12 })));
    return h('div', { class: 'issue-assignees-row' },
      names.length ? names.map(chip) : h('span', { class: 'muted' }, 'None'),
      p.state && names.length < LIMITS.assignees && assignPicker(names));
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

  function labelsBlock() {
    if (!data.labels.length && !data.permissions.state) return null; // no labels and no way to add one: no section
    return h('div', { class: 'issue-labels' },
      data.labels.length ? labelChips(data.labels, { colors: data.label_colors }) : h('span', { class: 'muted' }, 'None'),
      data.permissions.state && labelMenu());
  }

  /** A sidebar section: small muted heading over its body; no body, no section. */
  const sideSection = (title, body) => body && h('section', { class: 'issue-side-section' },
    h('h3', { class: 'issue-side-head' }, title), body);

  const deleteBlock = () => session?.user && h('div', { class: 'issue-side-danger' }, small('Delete issue', removeIssue, 'btn-danger'));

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
      h('div', { class: 'issue-meta' }, stateChip(data.state),
        h('span', { class: 'muted' }, `${data.author} opened this issue `, when(data.created))));
    setChildren(side, sideSection('Assignees', assigneesBlock()), sideSection('Labels', labelsBlock()), deleteBlock());
    setChildren(thread, bodyBox(), data.comments.map(commentView));
    syncComposer();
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
