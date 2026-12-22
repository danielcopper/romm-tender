import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

import { componentSource } from "../../test-utils/steamScope";

/**
 * Only the half that reaches the route: a page that is already open is adopted
 * through React's live fiber tree, which no test here has.
 */
describe("installing the game page section", () => {
  type Route = { $$typeof: symbol; type: (props: { renderFunc: () => ReactNode }) => ReactNode };

  async function installedOver(scope: Record<string, unknown>) {
    vi.resetModules();
    const decky = await import("@decky/ui");
    const patcher =
      await vi.importActual<typeof import("@decky/ui/dist/utils/patcher")>("@decky/ui/dist/utils/patcher");
    vi.mocked(decky.beforePatch).mockImplementation(patcher.beforePatch);
    vi.mocked(decky.afterPatch).mockImplementation(patcher.afterPatch);
    decky.moduleScopes.clear();
    decky.moduleScopes.set("chunk.js", scope);
    const { installGamePagePatch } = await import("./installGamePagePatch");
    const section = vi.fn((_args: unknown[], page: unknown) => [page, "section"] as ReactNode);
    return { handle: installGamePagePatch(section), section };
  }

  it("adds it to the page the route draws, on a client without webpackChunksteamui", async () => {
    expect("webpackChunksteamui" in window).toBe(false);
    const route: Route = { $$typeof: Symbol.for("react.memo"), type: (props) => props.renderFunc() };
    const router = componentSource(
      "function(){return(0,Y.jsx)(Zt,{path:$.Library.App.Root(),children:(0,Y.jsx)(ab,{renderFunc:e=>e})})}",
    );

    const { handle, section } = await installedOver({ cd: router, ab: route });

    expect(handle.installed).toBe(true);
    expect(route.type({ renderFunc: () => "page" })).toEqual(["page", "section"]);
    expect(section).toHaveBeenCalledTimes(1);
  });

  it("says so where the client has no such route", async () => {
    expect((await installedOver({})).handle.installed).toBe(false);
  });
});
