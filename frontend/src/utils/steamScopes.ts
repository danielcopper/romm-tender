/**
 * Tender's own reads of what Steam's modules declare without exporting it.
 *
 * Steam ships its interface as ES modules whose export names are
 * minified and whose exports leave most components out, so what is searched is
 * the variables of a module's scope. The package's `findVar` answers a question
 * about one variable; the ones here follow a name from one variable to another.
 */

import { moduleScopes } from "@decky/ui";

type Scope = Readonly<Record<string, unknown>>;

const REACT_MEMO = Symbol.for("react.memo");

/** A `React.memo` around a function, which is the one kind a patch can be installed on. */
export const isMemoComponent = (value: unknown): value is { type: (...args: never[]) => unknown } =>
  typeof value === "object" &&
  value !== null &&
  (value as { $$typeof?: unknown }).$$typeof === REACT_MEMO &&
  typeof (value as { type?: unknown }).type === "function";

/** What a declared component's code reads as: its own source, or that of the function a memo wraps. */
export function sourceOf(value: unknown): string | undefined {
  try {
    if (typeof value === "function") return String(value);
    return isMemoComponent(value) ? String(value.type) : undefined;
  } catch {
    return undefined;
  }
}

function* memoComponentsRenderedAt(scope: Scope, everySite: RegExp): Generator<object> {
  for (const name of Object.keys(scope)) {
    const source = sourceOf(scope[name]);
    if (source === undefined) continue;
    for (const [, renderedAs] of source.matchAll(everySite)) {
      const component = renderedAs === undefined ? undefined : scope[renderedAs];
      if (isMemoComponent(component)) yield component;
    }
  }
}

/**
 * The one memo component that code of Steam's renders at *site*, a pattern whose
 * first group captures the name the component is rendered by.
 *
 * The name is looked up in the scope the code was found in, which is why the
 * minifier may choose any. Nothing is also the answer where the matches lead to
 * two different components: the pattern then no longer identifies one, and the
 * start-up check reports the miss instead of a section or a glyph in a place
 * nobody has looked at.
 */
export function soleComponentAt(scopes: Iterable<Scope | undefined>, site: RegExp): object | undefined {
  const everySite = new RegExp(site, "g");
  let sole: object | undefined;
  for (const scope of scopes) {
    if (!scope) continue;
    for (const component of memoComponentsRenderedAt(scope, everySite)) {
      if (sole !== undefined && sole !== component) return undefined;
      sole = component;
    }
  }
  return sole;
}

/** {@link soleComponentAt}, asked of the running client. */
export const findComponentAt = (site: RegExp): object | undefined => soleComponentAt(moduleScopes.values(), site);

/**
 * Does the running client still use this class name — as a variable of its own,
 * or written into a component?
 */
export function clientUsesClass(
  className: string,
  scopes: Iterable<Scope | undefined> = moduleScopes.values(),
): boolean {
  for (const scope of scopes) {
    if (!scope) continue;
    for (const name of Object.keys(scope)) {
      const value = scope[name];
      if (value === className || sourceOf(value)?.includes(className)) return true;
    }
  }
  return false;
}

/** *className*, unless a class map named none or the running client no longer uses it. */
export const classInUse = (className: string | undefined): string | undefined =>
  className !== undefined && clientUsesClass(className) ? className : undefined;
