/** Everything searchable in a sigil, each with a `target` the editor knows how to reveal. */

const argNames = (item) => [item.name].flat().filter(Boolean).join(', ');
const isGroup = (item) => item.kind === 'group' || item.kind === 'mutex';

function argumentEntries(draft, key, items, path = []) {
  return items.flatMap((item, index) => {
    const here = [...path, index];
    const label = isGroup(item) ? item.title || item.kind : argNames(item) || '(unnamed)';
    const entry = {
      label, badge: isGroup(item) ? item.kind : 'argument', detail: `${draft.nameOf(key)}${item.help ? ` · ${item.help}` : ''}`,
      target: { type: 'argument', key, path: here },
    };
    return [entry, ...(isGroup(item) ? argumentEntries(draft, key, item.args ?? [], here) : [])];
  });
}

export function searchEntries(draft) {
  const commands = Object.entries(draft.commands).flatMap(([key, { def }]) => [
    {
      label: def.name ?? key, badge: 'command',
      detail: [key !== def.name && `key ${key}`, def.script && `script ${def.script}`, def.description ?? def.help].filter(Boolean).join(' · '),
      target: { type: 'command', key },
    },
    ...argumentEntries(draft, key, Array.isArray(def.args) ? def.args : []),
  ]);
  const files = Object.keys(draft.scripts).map((path) => ({
    label: path, badge: draft.isHelper(path) ? 'helper' : 'file', target: { type: 'file', path },
  }));
  return [...commands, ...files];
}
