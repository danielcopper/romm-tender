/**
 * What a variable of one of Steam's module scopes looks like to a search: a
 * function with a source, or a `React.memo` around one. The source is given as
 * text because the test transform rewrites the source of a real function.
 */

export const componentSource = (source: string) => Object.assign(() => null, { toString: () => source });

export const memoComponent = (source = "function(){}"): object => ({
  $$typeof: Symbol.for("react.memo"),
  type: componentSource(source),
});
