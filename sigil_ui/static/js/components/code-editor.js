import { h } from '../dom.js';
import { highlight } from './highlight.js';

/**
 * A textarea with syntax colouring: the real textarea (transparent text) sits on top of a <pre>
 * that renders the same text highlighted. Both must share font metrics, see .code-box in editor.css.
 */
export class CodeEditor {
  constructor({ lang, value = '', label, oninput }) {
    this.lang = lang;
    this.code = h('code');
    this.pre = h('pre', { class: 'code-hl', 'aria-hidden': 'true' }, this.code);
    this.textarea = h('textarea', {
      class: 'code code-input', spellcheck: false, wrap: 'off', 'aria-label': label, value,
      oninput: () => { this.#paint(); oninput?.(this.value); },
      onscroll: () => this.#sync(),
      onkeydown: (e) => this.#indent(e),
    });
    this.element = h('div', { class: 'code-box' }, this.pre, this.textarea);
    this.#paint();
  }

  get value() { return this.textarea.value; }

  set value(text) {
    this.textarea.value = text;
    this.#paint();
  }

  #paint() {
    // the trailing newline keeps the last (empty) line the same height in both layers
    this.code.innerHTML = `${highlight(this.textarea.value, this.lang)}\n`;
    this.#sync();
  }

  #sync() {
    this.code.style.transform = `translate(${-this.textarea.scrollLeft}px, ${-this.textarea.scrollTop}px)`;
  }

  /** Tab inserts spaces instead of leaving the field. */
  #indent(event) {
    if (event.key !== 'Tab' || event.shiftKey) return;
    event.preventDefault();
    const { selectionStart: at, selectionEnd: to, value } = this.textarea;
    const pad = this.lang === 'python' ? '    ' : '  ';
    this.textarea.value = `${value.slice(0, at)}${pad}${value.slice(to)}`;
    this.textarea.selectionStart = this.textarea.selectionEnd = at + pad.length;
    this.textarea.dispatchEvent(new Event('input'));
  }
}
