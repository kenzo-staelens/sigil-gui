import { icon } from '../../components/icons.js';
import { h, setChildren } from '../../dom.js';

const ICONS = { error: 'x', warning: 'alert' };

/** Output of sigil's own validation (parse, resolve, build) for the current draft. */
export class DiagnosticsTab {
  constructor(draft, runValidation) {
    this.draft = draft;
    this.runValidation = runValidation;
    this.element = h('section', { class: 'page narrow' });
    draft.subscribe((kind) => ['diagnostics', 'structure', 'content', 'manifest', 'scripts', 'reset'].includes(kind) && this.render());
    this.render();
  }

  onShow() { this.render(); }

  render() {
    const { diagnostics, diagnosticsStale } = this.draft;
    const errors = diagnostics.filter((d) => d.level === 'error').length;
    setChildren(this.element, 
      h('div', { class: 'page-head' }, h('h2', {}, 'Problems'),
        h('div', { class: 'page-actions' }, h('button', { type: 'button', class: 'btn-primary', onclick: this.runValidation }, 'Validate now'))),
      diagnosticsStale && h('div', { class: 'banner' }, 'You edited this sigil since the last validation.'),
      diagnostics.length
        ? h('ul', { class: 'diagnostics' }, diagnostics.map((d) => h('li', { class: `diag diag-${d.level}` },
          h('span', { class: 'diag-icon', 'aria-hidden': 'true' }, icon(ICONS[d.level], { size: 14 })), h('span', { class: 'sr-only' }, `${d.level}: `), d.message)))
        : h('p', { class: 'muted' }, 'No problems.'),
      errors > 0 && h('p', { class: 'muted' }, `${errors} error${errors === 1 ? '' : 's'} will stop the sigil from loading.`));
  }
}
