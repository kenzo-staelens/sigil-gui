import { api } from '../api.js';
import { menuItem } from './menu.js';

/** The two kinds of export as dropdown items (closing is handled by components/menu.js). Used by the editor's Export menu. */
export function exportItems(name) {
  return [
    menuItem('Archive (.zip)', null, { href: api.exportUrl(name), download: `${name}.zip` }),
    menuItem('For web', 'main.py runner', { href: api.exportWebUrl(name), download: `${name}-web.zip` }),
  ];
}
