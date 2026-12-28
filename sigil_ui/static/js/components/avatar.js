import { h } from '../dom.js';
import { session } from '../session.js';

const hue = (name) => [...name].reduce((n, c) => (n * 31 + c.charCodeAt(0)) % 360, 7);

let pictures = 0; // bumped when the signed-in user's picture changes, so their <img> URL changes too

/** Call after the signed-in user's picture was set or removed; the next render fetches it again. */
export const bumpAvatar = () => { pictures += 1; };

/** Initials on a colour taken from the name, like a default GitLab/GitHub avatar, with the picture over them. ``square`` is for teams. */
export const avatar = (name, size = 28, square = false) => {
  const picture = session.enabled && session.user && !square && h('img', {
    loading: 'lazy', alt: '',
    src: `/api/users/${encodeURIComponent(name)}/avatar${name === session.user ? `?v=${pictures}` : ''}`,
    onerror: (event) => event.target.remove(),
  });
  return h('span', { class: square ? 'avatar avatar-square' : 'avatar', 'aria-hidden': 'true', style: `--size:${size}px;--hue:${hue(name)}` },
    picture, name.slice(0, 2).toUpperCase());
};
