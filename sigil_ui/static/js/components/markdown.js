import { h } from '../dom.js';
import { issueHref } from '../issues-api.js';

/*
 * Tiny SAFE markdown: parse to a plain tree, then build DOM nodes with createElement/createTextNode only.
 * No innerHTML anywhere, so input can never become markup. Supported: paragraphs, headings (# to ###),
 * **bold**, *italic*, `code`, fenced code blocks, > quotes, - / 1. lists, [text](url) and bare http(s) links,
 * @username (a muted span, not a link) and #N (a link to issue N of the same sigil, when renderMarkdown gets one).
 * Links are accepted only when the parsed URL protocol is http or https.
 */

// groups: 1 code, 2 link text, 3 link url, 4 bold, 5 italic, 6 bare url, 7 @mention, 8 #issue number
const INLINE = /`([^`\n]+)`|\[([^\]\n]+)\]\(([^\s)]+)\)|\*\*(.+?)\*\*|\*([^*\n]+)\*|(https?:\/\/[^\s<>]+)|(?<![A-Za-z0-9_.@-])@([A-Za-z0-9][A-Za-z0-9_.@-]{0,63})|(?<![\w&/#])#(\d+)\b/g;

/** Returns the normalised URL when it is http(s), else null. */
export function safeUrl(text) {
  try {
    const url = new URL(text);
    return url.protocol === 'http:' || url.protocol === 'https:' ? url.href : null;
  } catch {
    return null;
  }
}

export function parseInline(text) {
  const nodes = [];
  let last = 0;
  const pushText = (to) => { if (to > last) nodes.push({ t: 'text', text: text.slice(last, to) }); };
  for (const m of text.matchAll(INLINE)) {
    pushText(m.index);
    last = m.index + m[0].length;
    if (m[1] !== undefined) nodes.push({ t: 'code', text: m[1] });
    else if (m[4] !== undefined) nodes.push({ t: 'strong', children: parseInline(m[4]) });
    else if (m[5] !== undefined) nodes.push({ t: 'em', children: parseInline(m[5]) });
    else if (m[2] !== undefined) {
      const href = safeUrl(m[3]);
      nodes.push(href ? { t: 'link', href, children: parseInline(m[2]) } : { t: 'text', text: m[0] });
    } else if (m[6] !== undefined) {
      const trail = /[.,;:!?)\]]+$/.exec(m[6])?.[0] ?? ''; // "see https://x.y." must not swallow the period
      const href = safeUrl(m[6].slice(0, m[6].length - trail.length));
      if (href) { nodes.push({ t: 'link', href, children: [{ t: 'text', text: m[6].slice(0, m[6].length - trail.length) }] }); if (trail) nodes.push({ t: 'text', text: trail }); }
      else nodes.push({ t: 'text', text: m[0] });
    } else if (m[7] !== undefined) nodes.push({ t: 'mention', name: m[7] });
    else nodes.push({ t: 'ref', number: m[8] });
  }
  pushText(text.length);
  return nodes;
}

const BULLET = /^\s*[-*] +(.*)$/;
const ORDERED = /^\s*\d+[.)] +(.*)$/;
const HEADING = /^(#{1,3}) +(.*)$/;

export function parseMarkdown(source) {
  const lines = String(source ?? '').replace(/\r\n?/g, '\n').split('\n');
  const blocks = [];
  let i = 0;
  const startsBlock = (line) => /^```/.test(line) || HEADING.test(line) || BULLET.test(line) || ORDERED.test(line) || /^>/.test(line);
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    if (/^```/.test(line)) {
      const code = [];
      for (i++; i < lines.length && !/^```/.test(lines[i]); i++) code.push(lines[i]);
      i++; // closing fence (an unclosed fence runs to the end, like GitHub)
      blocks.push({ t: 'fence', text: code.join('\n') });
    } else if (HEADING.test(line)) {
      const [, hashes, text] = HEADING.exec(line);
      blocks.push({ t: 'heading', level: hashes.length, children: parseInline(text) });
      i++;
    } else if (BULLET.test(line) || ORDERED.test(line)) {
      const ordered = !BULLET.test(line);
      const re = ordered ? ORDERED : BULLET;
      const items = [];
      for (; i < lines.length && re.test(lines[i]); i++) items.push(parseInline(re.exec(lines[i])[1]));
      blocks.push({ t: 'list', ordered, items });
    } else if (/^>/.test(line)) {
      const quoted = [];
      for (; i < lines.length && /^>/.test(lines[i]); i++) quoted.push(lines[i].replace(/^> ?/, ''));
      blocks.push({ t: 'quote', children: parseMarkdown(quoted.join('\n')) });
    } else {
      const para = [];
      for (; i < lines.length && lines[i].trim() && (!para.length || !startsBlock(lines[i])); i++) para.push(lines[i]);
      blocks.push({ t: 'paragraph', lines: para.map(parseInline) });
    }
  }
  return blocks;
}

// ctx = {sigil}: the sigil whose issues #N refers to (null = plain text)
function inlineDom(nodes, ctx) {
  return nodes.map((n) => {
    if (n.t === 'text') return n.text;
    if (n.t === 'code') return h('code', {}, n.text);
    if (n.t === 'link') return h('a', { href: n.href, target: '_blank', rel: 'noopener noreferrer nofollow' }, inlineDom(n.children, ctx));
    if (n.t === 'mention') return h('span', { class: 'mention' }, `@${n.name}`);
    if (n.t === 'ref') return ctx.sigil ? h('a', { href: issueHref(ctx.sigil, Number(n.number)), class: 'issue-ref' }, `#${n.number}`) : `#${n.number}`;
    return h(n.t, {}, inlineDom(n.children, ctx)); // strong | em
  });
}

function blockDom(block, ctx) {
  switch (block.t) {
    case 'fence': return h('pre', {}, h('code', {}, block.text));
    case 'heading': return h(`h${block.level + 3}`, {}, inlineDom(block.children, ctx)); // h4-h6: below the issue title
    case 'list': return h(block.ordered ? 'ol' : 'ul', {}, block.items.map((item) => h('li', {}, inlineDom(item, ctx))));
    case 'quote': return h('blockquote', {}, block.children.map((b) => blockDom(b, ctx)));
    default: return h('p', {}, block.lines.map((line, k) => [k > 0 && h('br'), inlineDom(line, ctx)]));
  }
}

/** Safe DOM for markdown text: a <div class="markdown">. Pass {sigil} so #N links to that sigil's issues. */
export const renderMarkdown = (source, { sigil = null } = {}) =>
  h('div', { class: 'markdown' }, parseMarkdown(source).map((block) => blockDom(block, { sigil })));
