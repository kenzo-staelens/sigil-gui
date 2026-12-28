import { h } from '../dom.js';

const hue = (name) => [...name].reduce((n, c) => (n * 31 + c.charCodeAt(0)) % 360, 7);

/** Initials on a colour taken from the name, like a default GitLab/GitHub avatar. ``square`` is for teams. */
export const avatar = (name, size = 28, square = false) =>
  h('span', { class: square ? 'avatar avatar-square' : 'avatar', 'aria-hidden': 'true', style: `--size:${size}px;--hue:${hue(name)}` },
    name.slice(0, 2).toUpperCase());
