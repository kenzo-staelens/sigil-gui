const PREFIX = 'sigil-ui:layout:';

/** Node positions are a UI concern, kept per browser and never written into sigil files. */
export const nodePositions = {
  load(key) {
    try {
      return new Map(Object.entries(JSON.parse(localStorage.getItem(PREFIX + key) ?? '{}')));
    } catch {
      return new Map();
    }
  },
  save(key, positions) {
    try {
      localStorage.setItem(PREFIX + key, JSON.stringify(Object.fromEntries(positions)));
    } catch {
      /* storage full or disabled: positions just won't persist */
    }
  },
};
