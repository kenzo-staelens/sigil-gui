import { any } from './any.js';
import { bool } from './bool.js';
import { combo } from './combo.js';
import { dependencyList } from './dependency-list.js';
import { dependencyPicks } from './dependency-picks.js';
import { int } from './int.js';
import { json } from './json.js';
import { select } from './select.js';
import { stringlist } from './stringlist.js';
import { text } from './text.js';
import { textarea } from './textarea.js';

/**
 * widget name (FieldSpec.widget from the server) -> factory.
 * A factory is (spec, value, emit, ctx, id) => HTMLElement; emit(undefined) unsets the key.
 * Supporting a new kind of field = add a file here and one line below.
 */
export const WIDGETS = {
  any, bool, combo, int, json, select, stringlist, text, textarea,
  'dependency-list': dependencyList,
  'dependency-picks': dependencyPicks,
};

export const createWidget = (spec, value, emit, ctx, id) =>
  (WIDGETS[spec.widget] ?? json)(spec, value, emit, ctx, id);
