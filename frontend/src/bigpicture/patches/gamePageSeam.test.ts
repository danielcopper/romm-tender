import { describe, expect, it, vi } from "vitest";

import { componentSource, memoComponent } from "../../test-utils/steamScope";
import { soleComponentAt } from "../../utils/steamScopes";
import { APP_DETAILS_ROUTE_SITE, wrapRouteRenderFunc } from "./gamePageSeam";

describe("the component Steam draws the game page's route with", () => {
  const route = memoComponent();
  const router = (path: string, props: string) =>
    memoComponent(`function(){return(0,Y.jsx)(Zt,{path:$.${path}(),children:(0,Y.jsx)(ab,{${props}})})}`);

  it("is found where the library's root renders it, on a client without webpackChunksteamui", () => {
    expect("webpackChunksteamui" in window).toBe(false);
    const scope = { cd: router("Library.App.Root", "renderFunc:e=>e"), ab: route, ef: memoComponent() };

    expect(soleComponentAt([scope], APP_DETAILS_ROUTE_SITE)).toBe(route);
  });

  it.each([
    ["another route", "Library.Collection.Root", "renderFunc:e=>e"],
    ["the library's root without a renderFunc", "Library.App.Root", "title:e"],
  ])("is not taken from %s", (_which, path, props) => {
    expect(soleComponentAt([{ cd: router(path, props), ab: route }], APP_DETAILS_ROUTE_SITE)).toBeUndefined();
  });

  it("is not taken from a component that only reads a renderFunc", () => {
    const reader = componentSource("function(e){return e.renderFunc&&e.renderFunc()}");

    expect(soleComponentAt([{ cd: reader, ab: route }], APP_DETAILS_ROUTE_SITE)).toBeUndefined();
  });
});

describe("what one render of the route component is owed", () => {
  it("wraps the renderFunc of props it has not seen", () => {
    const wrap = vi.fn();
    const props = { renderFunc: () => null };

    expect(wrapRouteRenderFunc([props], new WeakSet(), wrap)).toBe(true);
    expect(wrap).toHaveBeenCalledWith(props);
  });

  it("wraps the same props object once, however often it is rendered", () => {
    // Without Decky the router hands the route component the same props object
    // until it re-renders, so every render after the first would stack another
    // wrapper on the same function.
    const wrap = vi.fn();
    const wrapped = new WeakSet<object>();
    const props = { renderFunc: () => null };

    expect(wrapRouteRenderFunc([props], wrapped, wrap)).toBe(true);
    expect(wrapRouteRenderFunc([props], wrapped, wrap)).toBe(false);
    expect(wrap).toHaveBeenCalledTimes(1);
  });

  it("wraps a second props object carrying the same renderFunc", () => {
    // Beside a Decky the route's child is cloned per render, so the props object
    // is fresh every time while the function inside it is not. A guard kept per
    // component — or per renderFunc — would wrap the first render and no other,
    // and the section would appear once and never again.
    const wrap = vi.fn();
    const wrapped = new WeakSet<object>();
    const renderFunc = () => null;

    expect(wrapRouteRenderFunc([{ renderFunc }], wrapped, wrap)).toBe(true);
    expect(wrapRouteRenderFunc([{ renderFunc }], wrapped, wrap)).toBe(true);
    expect(wrap).toHaveBeenCalledTimes(2);
  });

  it("leaves props carrying no renderFunc alone", () => {
    // The desktop client's library router renders the same component and passes
    // no renderFunc at all.
    const wrap = vi.fn();
    expect(wrapRouteRenderFunc([{ children: null }], new WeakSet(), wrap)).toBe(false);
    expect(wrapRouteRenderFunc([{ renderFunc: "not a function" }], new WeakSet(), wrap)).toBe(false);
    expect(wrap).not.toHaveBeenCalled();
  });

  it("leaves a render with no props object at all alone", () => {
    const wrap = vi.fn();
    expect(wrapRouteRenderFunc([], new WeakSet(), wrap)).toBe(false);
    expect(wrapRouteRenderFunc([null], new WeakSet(), wrap)).toBe(false);
    expect(wrap).not.toHaveBeenCalled();
  });
});
