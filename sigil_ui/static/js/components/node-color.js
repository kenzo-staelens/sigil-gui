/** Graph colours come from the theme palette (--branch-1..8 in the css), so every theme stays readable. */
export const PALETTE_SIZE = 8;

export const paletteColor = (index) => `var(--branch-${(index % PALETTE_SIZE) + 1})`;

/** Stable colour per name (sigils): the same name looks the same everywhere. */
export function colorFor(name) {
  let hash = 0;
  for (const ch of String(name)) hash = (hash * 31 + ch.codePointAt(0)) >>> 0;
  return paletteColor(hash);
}
