/** Helpers over the `/api/graph` payload. Edge `{from, to}` means `from` depends on `to`. */

/** Sigils that depend directly on `name`. */
export const usedBy = (data, name) => [...new Set(data.edges.filter((e) => e.to === name && e.from !== name).map((e) => e.from))];
