import { moduleScopes } from "@decky/ui";
import { afterEach, describe, expect, it } from "vitest";

import { componentSource, memoComponent } from "../test-utils/steamScope";
import { classInUse, clientUsesClass, soleComponentAt } from "./steamScopes";

const SITE = /\)\(([\w$]+),\{site:/;

describe("the one component rendered at a site", () => {
  const rendersAt = (name: string) => componentSource(`function(){return(0,Y.jsx)(${name},{site:1})}`);

  it("is looked up by the name the code calls it, in the scope the code stands in", () => {
    const component = memoComponent();
    const scopes = [{ q$: memoComponent() }, { a: rendersAt("q$"), q$: component }];

    expect(soleComponentAt(scopes, SITE)).toBe(component);
  });

  it("is found in code a React.memo wraps", () => {
    const component = memoComponent();

    expect(soleComponentAt([{ a: memoComponent("function(){(0,Y.jsx)(b,{site:1})}"), b: component }], SITE)).toBe(
      component,
    );
  });

  it("is one component however many modules render it, each under a name of its own", () => {
    const component = memoComponent();
    const scopes = [
      { a: rendersAt("b"), b: component, c: rendersAt("b") },
      { d: rendersAt("e"), e: component },
    ];

    expect(soleComponentAt(scopes, SITE)).toBe(component);
  });

  it("is nothing where the sites lead to two components, rather than the first of them", () => {
    const scope = { a: rendersAt("b"), b: memoComponent(), c: rendersAt("d"), d: memoComponent() };

    expect(soleComponentAt([scope], SITE)).toBeUndefined();
  });

  it("passes over a name that is no memo component, and a scope nobody could resolve", () => {
    const component = memoComponent();
    const scopes = [
      undefined,
      { a: rendersAt("b"), b: () => null },
      { a: rendersAt("gone"), c: rendersAt("d"), d: component },
    ];

    expect(soleComponentAt(scopes, SITE)).toBe(component);
    expect(soleComponentAt([{ a: rendersAt("b"), b: { $$typeof: Symbol.for("react.memo") } }], SITE)).toBeUndefined();
  });

  it("goes on past a source that throws on being read", () => {
    const component = memoComponent();
    const unreadable = Object.assign(() => null, {
      toString: () => {
        throw new Error("no source");
      },
    });

    expect(soleComponentAt([{ a: unreadable, b: rendersAt("c"), c: component }], SITE)).toBe(component);
  });
});

describe("whether the running client still uses a class name", () => {
  it.each([
    ["a variable of its own", { a: "aB3-xyz" }],
    ["written into a function", { a: componentSource("function(){return{className:`aB3-xyz`}}") }],
    ["written into a memo's function", { a: memoComponent("function(){return{className:`aB3-xyz`}}") }],
  ])("it does as %s", (_where, scope) => {
    expect(clientUsesClass("aB3-xyz", [undefined, { other: 1 }, scope])).toBe(true);
  });

  it("it does not where Steam's build moved the name", () => {
    const scope = { a: "zz9-new", b: componentSource("function(){return{className:`zz9-new`}}") };

    expect(clientUsesClass("aB3-xyz", [scope])).toBe(false);
  });
});

describe("a class name off a class map", () => {
  afterEach(() => moduleScopes.clear());

  it("is answered only where the running client uses it", () => {
    moduleScopes.set("chunk.js", { a: "aB3-xyz" });

    expect(classInUse("aB3-xyz")).toBe("aB3-xyz");
    expect(classInUse("zz9-old")).toBeUndefined();
    expect(classInUse(undefined)).toBeUndefined();
  });
});
