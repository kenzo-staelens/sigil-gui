import { confirmDialog } from '../../components/dialog.js';
import { renderForm } from '../../components/form.js';
import { h } from '../../dom.js';
import { icon } from '../../components/icons.js';

export const ARG_KINDS = {
  argument: { label: 'Argument', schema: 'argument', fresh: () => ({ name: ['--option'] }) },
  group: { label: 'Group', schema: 'group', fresh: () => ({ kind: 'group', args: [] }) },
  mutex: { label: 'Mutually exclusive group', schema: 'mutex', fresh: () => ({ kind: 'mutex', args: [] }) },
};
const HIDDEN_KEYS = ['kind', 'args'];

const kindOf = (item) => (ARG_KINDS[item.kind] ? item.kind : 'argument');

function summaryText(item) {
  if (kindOf(item) !== 'argument') return item.title || ARG_KINDS[kindOf(item)].label;
  const names = Array.isArray(item.name) ? item.name : [item.name];
  return names.filter(Boolean).join(', ') || '(unnamed)';
}

function summaryChips(item) {
  if (kindOf(item) !== 'argument') return [`${(item.args ?? []).length} inside`];
  return [item.action, item.type, item.required && 'required', item.default !== undefined && `default ${JSON.stringify(item.default)}`]
    .filter(Boolean);
}

/** Editable list of arguments and (nested) groups for one command or group. Mutates `items`. */
export class ArgsEditor {
  /** `reveal`: index path (e.g. [2, 0]) of an argument to open and scroll to, used by search and argument nodes. */
  constructor({ items, schema, ctx, onChange, reveal }) {
    this.items = items;
    this.reveal = reveal;
    this.schema = schema;
    this.ctx = ctx;
    this.onChange = onChange;
    this.list = h('div', { class: 'args-list' });
    this.element = h('div', { class: 'args-editor' }, this.list, this.#addBar());
    this.#renderList();
    this.reveal = undefined; // only the first render opens it
    if (reveal?.length === 1) queueMicrotask(() => this.list.children[reveal[0]]?.scrollIntoView({ block: 'nearest' }));
  }

  #addBar() {
    return h('div', { class: 'args-add' },
      Object.entries(ARG_KINDS).map(([kind, def]) => h('button', { type: 'button', onclick: () => this.#add(kind) }, icon('plus'), def.label)));
  }

  #add(kind) {
    this.items.push(ARG_KINDS[kind].fresh());
    this.onChange('content');
    this.#renderList(this.items.length - 1);
  }

  #move(index, delta) {
    const target = index + delta;
    if (target < 0 || target >= this.items.length) return;
    [this.items[index], this.items[target]] = [this.items[target], this.items[index]];
    this.onChange('content');
    this.#renderList(target);
  }

  #duplicate(index) {
    this.items.splice(index + 1, 0, structuredClone(this.items[index]));
    this.onChange('content');
    this.#renderList(index + 1);
  }

  async #remove(index) {
    const ok = await confirmDialog(`Remove "${summaryText(this.items[index])}"?`, { confirmLabel: 'Remove', danger: true });
    if (!ok) return;
    this.items.splice(index, 1);
    this.onChange('content');
    this.#renderList();
  }

  #renderList(openIndex) {
    this.list.replaceChildren(...this.items.map((item, i) => this.#card(item, i, i === openIndex || i === this.reveal?.[0])));
    if (!this.items.length) this.list.append(h('p', { class: 'muted' }, 'No arguments yet.'));
    if (openIndex !== undefined) this.list.querySelectorAll('.arg-body input, .arg-body textarea')[0]?.focus();
  }

  #body(item, index) {
    const kind = kindOf(item);
    const form = renderForm({
      fields: this.schema[ARG_KINDS[kind].schema], data: item, ctx: this.ctx, hidden: HIDDEN_KEYS, mono: ['name', 'dest'],
      onChange: () => { this.onChange('content'); this.#refreshHeader(item); },
    });
    if (kind === 'argument') return form;
    item.args = Array.isArray(item.args) ? item.args : [];
    const reveal = index === this.reveal?.[0] ? this.reveal.slice(1) : undefined;
    const nested = new ArgsEditor({ items: item.args, schema: this.schema, ctx: this.ctx, reveal, onChange: (k) => { this.onChange(k); this.#refreshHeader(item); } });
    return h('div', { class: 'form' }, form, h('h4', {}, 'Inside this group'), nested.element);
  }

  #refreshHeader(item) {
    const card = this.cards?.get(item);
    if (!card) return;
    card.title.textContent = summaryText(item);
    card.chips.replaceChildren(...summaryChips(item).map((c) => h('span', { class: 'chip' }, c)));
  }

  #card(item, index, open) {
    this.cards ??= new WeakMap();
    const body = h('div', { class: 'arg-body', hidden: !open }, this.#body(item, index));
    const title = h('span', { class: 'arg-title mono' }, summaryText(item));
    const chips = h('span', { class: 'arg-chips' }, summaryChips(item).map((c) => h('span', { class: 'chip' }, c)));
    const toggle = h('button', {
      type: 'button', class: 'btn-quiet arg-toggle', 'aria-expanded': String(open),
      onclick: () => { body.hidden = !body.hidden; toggle.setAttribute('aria-expanded', String(!body.hidden)); },
    }, icon('chevron-right', { size: 14 }), title, chips);
    const tool = (label, text, fn, extra = '') => h('button', { type: 'button', class: `btn-icon btn-quiet ${extra}`, 'aria-label': label, title: label, onclick: fn }, text);
    this.cards.set(item, { title, chips });
    return h('div', { class: `arg-card arg-${kindOf(item)}` },
      h('div', { class: 'arg-head' }, toggle,
        tool('Move up', icon('arrow-up', { size: 14 }), () => this.#move(index, -1)), tool('Move down', icon('arrow-down', { size: 14 }), () => this.#move(index, 1)),
        tool('Duplicate', icon('copy', { size: 14 }), () => this.#duplicate(index)), tool('Remove', icon('x', { size: 14 }), () => this.#remove(index), 'btn-danger')),
      body);
  }
}
