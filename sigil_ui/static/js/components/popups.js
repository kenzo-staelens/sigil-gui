/**
 * One Esc for every popup. Menus, popovers and the inspector sheet register here while open; dialogs register too
 * (dialog.js), so the order is known. Esc closes only the topmost open one: a menu inside a dialog closes first, then the dialog.
 * Entries are {isOpen(): boolean, close?(): void, native?: boolean}. native = a <dialog>, which the browser closes on Esc itself.
 */
const stack = [];

/** Mark a popup as open (or open again): it becomes the topmost. Closed entries are dropped on the way. */
export function track(popup) {
  const rest = stack.filter((p) => p !== popup && p.isOpen());
  rest.push(popup);
  stack.splice(0, stack.length, ...rest);
}

function topmost() {
  for (let i = stack.length - 1; i >= 0; i -= 1) {
    if (stack[i].isOpen()) return stack[i];
  }
  return null;
}

// capture phase: runs before the focused element's own Esc handlers, so only the topmost popup reacts
document.addEventListener('keydown', (event) => {
  if (event.key !== 'Escape' || event.isComposing) return; // IME: Esc cancels the composition
  if (event.target.tagName === 'SELECT') return; // an open native <select> takes Esc itself
  // a suggestion list (combo, suggest input) closes through its own handler; keep a dialog above it open
  if (event.target.matches?.('[role="combobox"][aria-expanded="true"]')) {
    event.preventDefault();
    return;
  }
  const top = topmost();
  if (!top || top.native) return; // a dialog on top: the browser closes it
  event.preventDefault(); // also stops the dialog underneath from closing
  event.stopPropagation();
  top.close();
}, true);
