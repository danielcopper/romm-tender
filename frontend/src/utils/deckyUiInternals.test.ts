/**
 * The predicates Tender's lookups of Steam's components and stores are found
 * by. Whether they answer on the client that is running is the start-up check's to
 * ask (`boot/steamModules.ts`); what a predicate answers for one value, or for the
 * scopes handed to it, is decidable here.
 */

import { afterEach, describe, expect, it, vi } from "vitest";

import { componentSource, memoComponent } from "../test-utils/steamScope";
import { rendersNamed } from "./deckyUiInternals";

describe("rendersNamed", () => {
  const component = memoComponent;

  it("answers for a component whose render function's source names the component", () => {
    expect(rendersNamed("QuickAccessMenuBrowserView")(component("function(){return QuickAccessMenuBrowserView}"))).toBe(
      true,
    );
  });

  it("answers no for a component that names another, and for a value with no render function", () => {
    const named = rendersNamed("QuickAccessMenuBrowserView");
    expect(named(component("function(){return QuickAccessMenuEmbedded}"))).toBe(false);
    expect(named(componentSource("function(){return QuickAccessMenuBrowserView}"))).toBe(false);
    expect(named({})).toBe(false);
    expect(named(null)).toBe(false);
  });

  it("answers no rather than ending the search where reading the source throws", () => {
    const unreadable = Object.assign(() => null, {
      toString: () => {
        throw new Error("boom");
      },
    });
    const throwing = { $$typeof: Symbol.for("react.memo"), type: unreadable };
    expect(rendersNamed("QuickAccessMenuBrowserView")(throwing)).toBe(false);
  });
});

/** This module as it evaluates over *scopes*, searched by the package's own `findVar`. */
async function evaluatedOver(...scopes: Record<string, unknown>[]): Promise<typeof import("./deckyUiInternals")> {
  vi.resetModules();
  const real = await vi.importActual<typeof import("@decky/ui/dist/module-system")>("@decky/ui/dist/module-system");
  const decky = await import("@decky/ui");
  real.moduleScopes.clear();
  decky.moduleScopes.clear();
  for (const [at, scope] of scopes.entries()) {
    real.moduleScopes.set(`chunk-${at}.js`, scope);
    decky.moduleScopes.set(`chunk-${at}.js`, scope);
  }
  vi.mocked(decky.findVar).mockImplementation(real.findVar);
  return import("./deckyUiInternals");
}

afterEach(() => {
  vi.resetModules();
  vi.restoreAllMocks();
});

describe("Steam's Quick Access renderers", () => {
  it("are found by the component name each one's body spells, on a client without webpackChunksteamui", async () => {
    expect("webpackChunksteamui" in window).toBe(false);
    const browserView = memoComponent("function(){return QuickAccessMenuBrowserView}");
    const embedded = memoComponent("function(){return QuickAccessMenuEmbedded}");

    const evaluated = await evaluatedOver({ a: 1, b: null }, { c: memoComponent(), d: embedded, e: browserView });

    expect(evaluated.QuickAccessMenuBrowserView).toBe(browserView);
    expect(evaluated.QuickAccessMenuEmbedded).toBe(embedded);
  });

  it("are missing where nothing spells the names", async () => {
    const evaluated = await evaluatedOver({ a: memoComponent() });

    expect(evaluated.QuickAccessMenuBrowserView).toBeUndefined();
    expect(evaluated.QuickAccessMenuEmbedded).toBeUndefined();
  });
});

describe("ControllerGlyph", () => {
  const glyphIn = async (scope: Record<string, unknown>): Promise<unknown> =>
    (await evaluatedOver(scope)).ControllerGlyph;
  const draws = (props: string) => componentSource(`function(e){return(0,Y.jsx)(ab,{${props}})}`);

  it.each(["button:e.button,bKnockout:!0", "className:x,button:2,size:`sm`,bKnockout:!0,style:t"])(
    "is the component Steam draws a silhouette with: {%s}",
    async (props) => {
      const glyph = memoComponent();

      expect(await glyphIn({ a: draws(props), ab: glyph, other: memoComponent() })).toBe(glyph);
    },
  );

  it("is not a component drawn without the silhouette", async () => {
    expect(await glyphIn({ a: draws("button:e.button"), ab: memoComponent() })).toBeUndefined();
  });

  it("does not run two components' props together", async () => {
    const two = componentSource("function(){return[(0,Y.jsx)(ab,{button:1}),(0,Y.jsx)(cd,{bKnockout:!0})]}");

    expect(await glyphIn({ a: two, ab: memoComponent(), cd: memoComponent() })).toBeUndefined();
  });
});

describe("FriendsUIStore", () => {
  /** The store as Steam's class makes it: the field on the instance, the getter on its prototype. */
  class Store {
    m_bQamFriendsExpanded = false;
    get qamFriendsExpanded(): boolean {
      return this.m_bQamFriendsExpanded;
    }
  }

  it("is found by the field its message handler sets and the getter the wrapper reads, and is not its class", async () => {
    const store = new Store();

    const evaluated = await evaluatedOver({ a: { qamFriendsExpanded: false }, b: Store, c: store });

    expect(evaluated.FriendsUIStore).toBe(store);
  });

  it("is not a variable that has the field but not the getter", async () => {
    const evaluated = await evaluatedOver({ a: { m_bQamFriendsExpanded: false } });

    expect(evaluated.FriendsUIStore).toBeUndefined();
  });
});

describe("ToastRenderer", () => {
  it("is the function whose body hands a notification on", async () => {
    const renderer = componentSource("function(e){return{controller:`notification`,method:e}}");

    const evaluated = await evaluatedOver({ a: componentSource("function(){}"), b: renderer });

    expect(evaluated.ToastRenderer).toBe(renderer);
  });

  it("is found past a function whose source throws on being read", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    const renderer = componentSource("function(e){return{controller:`notification`,method:e}}");
    const unreadable = Object.assign(() => null, {
      toString: () => {
        throw new Error("no source");
      },
    });

    expect((await evaluatedOver({ a: unreadable, b: renderer })).ToastRenderer).toBe(renderer);
  });
});
