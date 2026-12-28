import { h, setChildren } from '../dom.js';
import { combo } from './combo.js';
import { icon } from '../components/icons.js';

const nameOf = (entry) => (typeof entry === 'string' ? entry : entry?.name ?? '');

/** Manifest `depends`: names from the repository; keeps the long {name, datasource} form. */
export function dependencyList(spec, value, emit, ctx, id) {
  const entries = Array.isArray(value) ? value.map((e) => (e && typeof e === 'object' ? { ...e } : e)) : [];
  const root = h('div', { class: 'list-widget', id });
  const inRepository = (name) => (ctx.options?.repository ?? []).includes(name);

  const commit = () => {
    const filled = entries.filter((e) => nameOf(e) !== '');
    emit(filled.length ? filled : undefined);
  };
  const rename = (i, name) => {
    entries[i] = typeof entries[i] === 'object' ? { ...entries[i], name } : name;
    commit();
  };
  const showStatus = (el, name) => {
    const known = inRepository(name);
    setChildren(el, icon(known ? 'check' : 'alert', { size: 14 }), known ? ' in repository' : ' not in repository');
    el.classList.toggle('dep-ok', known);
    el.classList.toggle('dep-missing', !known);
  };
  const row = (entry, i) => {
    const status = h('span', { class: 'status' });
    showStatus(status, nameOf(entry));
    // combo, not <datalist>: the browser's own popup floats loose inside scrolled panels
    const picker = combo({ options: ctx.options?.repository ?? [] }, nameOf(entry), (value) => {
      const name = String(value ?? '');
      rename(i, name);
      showStatus(status, name);
    }, ctx);
    picker.querySelector('input').setAttribute('aria-label', `Dependency ${i + 1}`);
    return h('div', { class: 'list-row' },
      picker,
      status,
      h('button', {
        type: 'button', class: 'btn-icon', 'aria-label': `Remove dependency ${i + 1}`,
        onclick: () => { entries.splice(i, 1); commit(); render(); },
      }, icon('x', { size: 14 })));
  };
  const add = () => {
    entries.push('');
    render();
    root.querySelectorAll('input[type=text]')[entries.length - 1]?.focus();
  };
  function render() {
    setChildren(root,
      entries.map((entry, i) => row(entry, i)),
      h('div', {}, h('button', { type: 'button', onclick: add }, icon('plus'), 'Add dependency')));
  }
  render();
  return root;
}
