/** Tiny syntax highlighters (python, yaml) -> html string. Not parsers: good enough to read code by. */
const esc = (t) => t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const wrap = (cls, text) => `<span class="tok-${cls}">${esc(text)}</span>`;

const PY_KEYWORDS = new Set('and as assert async await break class continue def del elif else except finally for from global if import in is lambda nonlocal not or pass raise return try while with yield match case'.split(' '));
const PY_CONSTANTS = new Set(['True', 'False', 'None', 'self']);
const PY_TOKEN = /(?<comment>#[^\n]*)|(?<string>[rbfuRBFU]{0,2}(?:"""[\s\S]*?(?:"""|$)|'''[\s\S]*?(?:'''|$)|"(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?))|(?<deco>@[\w.]+)|(?<number>\b\d[\d_]*(?:\.\d+)?\b)|(?<word>[A-Za-z_]\w*)/g;

function python(text) {
  let out = '';
  let last = 0;
  let afterDef = false;
  for (const m of text.matchAll(PY_TOKEN)) {
    out += esc(text.slice(last, m.index));
    last = m.index + m[0].length;
    const [kind] = Object.entries(m.groups).find(([, v]) => v !== undefined);
    if (kind !== 'word') { out += wrap(kind, m[0]); continue; }
    const word = m[0];
    if (PY_KEYWORDS.has(word)) out += wrap('keyword', word);
    else if (PY_CONSTANTS.has(word)) out += wrap('constant', word);
    else if (afterDef) out += wrap('func', word);
    else out += esc(word);
    afterDef = word === 'def' || word === 'class';
  }
  return out + esc(text.slice(last));
}

const YAML_SCALAR = /^(true|false|null|yes|no|~)$/i;

function yamlValue(value) {
  const trimmed = value.trim();
  if (!trimmed) return esc(value);
  const lead = esc(value.slice(0, value.indexOf(trimmed)));
  const tail = esc(value.slice(value.indexOf(trimmed) + trimmed.length));
  if (/^["']/.test(trimmed)) return lead + wrap('string', trimmed) + tail;
  if (YAML_SCALAR.test(trimmed)) return lead + wrap('constant', trimmed) + tail;
  if (/^-?\d[\d_.]*$/.test(trimmed)) return lead + wrap('number', trimmed) + tail;
  if (/^[&*!]/.test(trimmed)) return lead + wrap('deco', trimmed) + tail;
  return esc(value);
}

/** Position of a comment-starting `#` (at line start or after whitespace, outside quotes), or -1. */
function yamlCommentAt(line) {
  let quote = null;
  for (let i = 0; i < line.length; i += 1) {
    const ch = line[i];
    if (quote) {
      if (ch === quote) quote = null;
    } else if (ch === '"' || ch === "'") {
      quote = ch;
    } else if (ch === '#' && (i === 0 || /\s/.test(line[i - 1]))) {
      return i;
    }
  }
  return -1;
}

function yamlLine(line) {
  const at = yamlCommentAt(line);
  const body = at < 0 ? line : line.slice(0, at);
  const comment = at < 0 ? '' : wrap('comment', line.slice(at));
  const key = body.match(/^(\s*(?:-\s+)*)([^\s#:'"-][^:#]*?|"[^"]*"|'[^']*')(:)(\s.*|)$/);
  if (key) return `${esc(key[1])}${wrap('key', key[2])}${esc(key[3])}${yamlValue(key[4])}${comment}`;
  const item = body.match(/^(\s*-\s+)(.*)$/);
  if (item) return `${esc(item[1])}${yamlValue(item[2])}${comment}`;
  return yamlValue(body) + comment;
}

const yaml = (text) => text.split('\n').map(yamlLine).join('\n');

const LANGUAGES = { python, yaml };

export function highlight(text, lang) {
  return (LANGUAGES[lang] ?? esc)(text);
}
