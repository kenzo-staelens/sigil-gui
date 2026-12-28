import { api } from '../../api.js';
import { CodeEditor } from '../../components/code-editor.js';
import { toastError } from '../../components/toast.js';
import { h } from '../../dom.js';

/** Manifest + command definitions as editable yaml, an alternative to the node editor. */
export class CodeTab {
  constructor(draft) {
    this.draft = draft;
    this.pending = false; // text edited but not yet applied to the draft
    this.error = h('div', { class: 'banner banner-error', role: 'alert', hidden: true });
    this.text = new CodeEditor({
      lang: 'yaml', label: 'Sigil definition as yaml', oninput: () => this.#setPending(true),
    });
    this.applyBtn = h('button', { type: 'button', class: 'btn-primary', onclick: () => this.flush() }, 'Apply to editor');
    this.discardBtn = h('button', { type: 'button', onclick: () => this.#load() }, 'Discard edits');
    this.element = h('section', { class: 'code-pane' },
      h('div', { class: 'code-head' },
        h('p', { class: 'muted' }, 'Apply updates the editor; Save to persist.'),
        h('div', { class: 'page-actions' }, this.discardBtn, this.applyBtn)),
      this.error, this.text.element);
    draft.subscribe((kind) => kind === 'reset' && this.#load());
    this.#setPending(false);
    this.#load();
  }

  onShow() { if (!this.pending) this.#load(); }

  /** Apply pending edits; false (with the error shown) if they do not parse. */
  async flush() {
    if (!this.pending) return true;
    try {
      this.draft.applyCode(await api.codeParse(this.text.value));
      this.error.hidden = true;
      this.#setPending(false);
      return true;
    } catch (e) {
      this.error.textContent = e.message;
      this.error.hidden = false;
      return false;
    }
  }

  async #load() {
    try {
      this.text.value = (await api.codeRender(this.draft.view)).text;
      this.error.hidden = true;
      this.#setPending(false);
    } catch (e) { toastError(e); }
  }

  #setPending(value) {
    this.pending = value;
    this.applyBtn.disabled = !value;
    this.discardBtn.disabled = !value;
    this.onPending?.();
  }
}
