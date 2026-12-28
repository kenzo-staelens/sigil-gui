/**
 * Inline SVG icons on a 16px grid, GitHub-octicon-like. Use these instead of unicode glyphs.
 * Built with createElementNS only (no innerHTML). Strokes use currentColor; the dots are filled.
 */
const NS = 'http://www.w3.org/2000/svg';
const FILL = { fill: 'currentColor', stroke: 'none' };
const circle = (cx, cy, r, extra = {}) => ['circle', { cx, cy, r, ...extra }];
const dot = (cx, cy, r) => ['circle', { cx, cy, r, ...FILL }];
const path = (d) => ['path', { d }];

const SHAPES = {
  'issue-open': [circle(8, 8, 6.25), dot(8, 8, 1.9)],
  'issue-closed': [circle(8, 8, 6.25), path('M5.3 8.2l1.9 1.9 3.6-3.8')],
  check: [path('M3 8.6l3.1 3.1L13 4.6')],
  search: [circle(7, 7, 4.5), path('M10.3 10.3l3.2 3.2')],
  gear: [circle(8, 8, 5.2, { 'stroke-width': 2.8, 'stroke-dasharray': '2.2 1.9' }), circle(8, 8, 3.9), circle(8, 8, 1.8)],
  pencil: [path('M10.8 2.9l2.3 2.3L5.6 12.7l-3 .7.7-3z')],
  download: [path('M8 2.5v7.5M4.8 7.2L8 10.4l3.2-3.2M3 13.5h10')],
  fork: [circle(4, 3.5, 1.7), circle(4, 12.5, 1.7), circle(12, 4.5, 1.7), path('M4 5.2v5.6M12 6.2c0 3.2-8 2.2-8 5.1')],
  more: [dot(3, 8, 1.3), dot(8, 8, 1.3), dot(13, 8, 1.3)],
  bell: [path('M4 11.2V7a4 4 0 018 0v4.2l1 1.3H3z'), path('M6.6 13.8a1.5 1.5 0 002.8 0')],
  comment: [path('M2.5 3.5h11v7H7l-3 2.5v-2.5H2.5z')],
  trash: [path('M2.8 4.2h10.4M6.2 4.2V2.8h3.6v1.4M4.2 4.2l.6 9h6.4l.6-9')],
  x: [path('M4 4l8 8M12 4l-8 8')],
  'chevron-down': [path('M4.5 6.5L8 10l3.5-3.5')],
  tag: [path('M2.5 2.5h5l6 6-5 5-6-6z'), dot(5.2, 5.2, 0.9)],
  person: [circle(8, 5.5, 2.8), path('M2.8 14c.3-2.9 2.5-4.8 5.2-4.8s4.9 1.9 5.2 4.8')],
  link: [path('M6.8 9.2a2.6 2.6 0 003.7 0l2.2-2.2a2.6 2.6 0 00-3.7-3.7l-.6.6'), path('M9.2 6.8a2.6 2.6 0 00-3.7 0L3.3 9a2.6 2.6 0 003.7 3.7l.6-.6')],
  plus: [path('M8 3v10M3 8h10')],
  minus: [path('M3 8h10')],
  undo: [path('M5 4L2.5 6.5 5 9'), path('M2.5 6.5h6.5a4 4 0 010 8H7')],
  redo: [path('M11 4l2.5 2.5L11 9'), path('M13.5 6.5H7a4 4 0 000 8h2')],
  save: [path('M2.5 2.5h9l2 2v9h-11z'), path('M5 2.5v3.5h5V2.5'), path('M5 13.5V9.5h6v4')],
  upload: [path('M8 10.5V2.5M4.8 5.7L8 2.5l3.2 3.2M3 13.5h10')],
  copy: [path('M5.5 5.5h7v7h-7z'), path('M3.5 10.5v-8h8')],
  fit: [path('M2 6V2h4M10 2h4v4M14 10v4h-4M6 14H2v-4')],
  layout: [path('M5.5 1.5h5v3h-5zM1.5 11.5h4v3h-4zM10.5 11.5h4v3h-4zM8 4.5v3M3.5 11.5V8h9v3.5')],
  sun: [circle(8, 8, 2.8), path('M8 1.5v1.5M8 13v1.5M1.5 8H3M13 8h1.5M3.4 3.4l1 1M11.6 11.6l1 1M3.4 12.6l1-1M11.6 4.4l1-1')],
  moon: [path('M13 9.5A5.5 5.5 0 016.5 3a5.5 5.5 0 106.5 6.5z')],
  contrast: [circle(8, 8, 5.5), ['path', { d: 'M8 2.5a5.5 5.5 0 010 11z', ...FILL }]],
  'sign-out': [path('M6 2.5H3.5v11H6'), path('M9.5 5.5L12 8l-2.5 2.5M12 8H6')],
  external: [path('M9 2.5h4.5V7M13.5 2.5L7.5 8.5M11.5 9.5v4h-9v-9h4')],
  graph: [circle(4, 4, 1.8), circle(12, 4, 1.8), circle(8, 12, 1.8), path('M5.6 5.2L7 10.6M10.4 5.2L9 10.6M5.8 4h4.4')],
  'chevron-right': [path('M6.5 4.5L10 8l-3.5 3.5')],
  'chevron-left': [path('M9.5 4.5L6 8l3.5 3.5')],
  'arrow-up': [path('M8 13V3M4 7l4-4 4 4')],
  'arrow-down': [path('M8 3v10M4 9l4 4 4-4')],
  alert: [path('M8 2.5L14 13H2z'), path('M8 6.5v3'), dot(8, 11.2, 0.9)],
  folder: [path('M1.5 3.5h4l1.5 1.5h7.5v7.5h-13z')],
};

const setAttrs = (el, attrs) => { for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, String(value)); };

/** icon('issue-open', {size: 16}) -> an <svg> element, decorative (aria-hidden). Name the control, not the icon. */
export function icon(name, { size = 16 } = {}) {
  const shapes = SHAPES[name];
  if (!shapes) throw new Error(`Unknown icon: ${name}`);
  const svg = document.createElementNS(NS, 'svg');
  setAttrs(svg, { class: 'icon', width: size, height: size, viewBox: '0 0 16 16', fill: 'none', stroke: 'currentColor',
    'stroke-width': 1.5, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true', focusable: 'false' });
  for (const [tag, attrs] of shapes) {
    const el = document.createElementNS(NS, tag);
    setAttrs(el, attrs);
    svg.append(el);
  }
  return svg;
}
