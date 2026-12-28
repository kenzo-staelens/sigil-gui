import { api } from '../api.js';
import { h } from '../dom.js';
import { renderAccount } from './account.js';
import { bumpAvatar } from './avatar.js';
import { confirmDialog } from './dialog.js';
import { icon } from './icons.js';
import { toastError } from './toast.js';

const MAX_BYTES = 256 * 1024; // the server's cap (avatar_handlers.py)

const readImage = (file) => new Promise((resolve, reject) => {
  const url = URL.createObjectURL(file);
  const image = new Image();
  image.onload = () => { URL.revokeObjectURL(url); resolve(image); };
  image.onerror = () => { URL.revokeObjectURL(url); reject(new Error('That file is not an image.')); };
  image.src = url;
});

/** The image centre-cropped to a square of ``side`` pixels, encoded as PNG. */
const squarePng = (image, side) => {
  const edge = Math.min(image.naturalWidth, image.naturalHeight);
  const canvas = h('canvas', { width: side, height: side });
  canvas.getContext('2d').drawImage(image, (image.naturalWidth - edge) / 2, (image.naturalHeight - edge) / 2, edge, edge, 0, 0, side, side);
  return new Promise((resolve) => canvas.toBlob(resolve, 'image/png'));
};

async function upload(file, onChange) {
  const image = await readImage(file);
  let blob = await squarePng(image, 256);
  if (blob.size > MAX_BYTES) blob = await squarePng(image, 128);
  await api.account.setAvatar(blob);
  bumpAvatar();
  renderAccount();
  onChange?.();
}

/** Upload and remove the signed-in user's picture as two icon buttons. ``onChange`` runs after either succeeds. */
export function avatarControls(onChange) {
  const input = h('input', {
    type: 'file', accept: 'image/*', hidden: true,
    onchange: () => {
      const [file] = input.files;
      input.value = '';
      if (file) upload(file, onChange).catch(toastError);
    },
  });
  const remove = async () => {
    if (!(await confirmDialog('Your initials show instead.', { title: 'Remove picture?', confirmLabel: 'Remove', danger: true }))) return;
    try {
      await api.account.removeAvatar();
      bumpAvatar();
      renderAccount();
      onChange?.();
    } catch (error) {
      toastError(error);
    }
  };
  return h('div', { class: 'avatar-actions' },
    input,
    h('button', { type: 'button', class: 'btn btn-quiet', title: 'Upload picture', 'aria-label': 'Upload picture', onclick: () => input.click() }, icon('upload')),
    h('button', { type: 'button', class: 'btn btn-quiet', title: 'Remove picture', 'aria-label': 'Remove picture', onclick: remove }, icon('trash')));
}
