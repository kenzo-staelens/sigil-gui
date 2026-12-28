/** Parse what a person typed into a JSON-ish value: 8080, true, [1,2] or plain text. */
export function parseLoose(text) {
  if (text.trim() === '') return undefined;
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

/** Inverse of parseLoose: show strings bare unless that would read back as another type. */
export function formatLoose(value) {
  if (value === undefined || value === null) return '';
  if (typeof value === 'string' && parseLoose(value) === value) return value;
  return JSON.stringify(value);
}
