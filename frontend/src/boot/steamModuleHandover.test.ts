import { afterEach, describe, expect, it, vi } from "vitest";

/** Two bundles, each with its own copy of the package's maps: a module registry reset between them. */
async function bundle() {
  vi.resetModules();
  const system = await import("@decky/ui/dist/module-system");
  const handover = await import("./steamModuleHandover");
  return { modules: system.modules, scopes: system.moduleScopes, ...handover };
}

const left = () => (window as unknown as { __TENDER_STEAM_MODULES?: unknown }).__TENDER_STEAM_MODULES;

afterEach(() => {
  delete (window as unknown as { __TENDER_STEAM_MODULES?: unknown }).__TENDER_STEAM_MODULES;
});

describe("handing Steam's modules from one bundle to the next", () => {
  it("gives the panel's own copy of the maps what the first bundle searched, and leaves nothing behind", async () => {
    const module = { a: 1 };
    const scope = { hidden: 2 };
    const first = await bundle();
    first.modules.set("library.js", module);
    first.scopes.set("library.js", scope);
    first.leaveSteamModules();

    const panel = await bundle();
    expect(panel.modules).not.toBe(first.modules);
    await import("./takeSteamModules");

    expect(panel.modules.get("library.js")).toBe(module);
    expect(panel.scopes.get("library.js")).toBe(scope);
    expect(left()).toBeUndefined();
  });

  it("leaves the maps as they are where nothing was left, as beside Decky Loader", async () => {
    const panel = await bundle();
    panel.modules.set("library.js", 1);

    panel.takeSteamModules();

    expect([...panel.modules]).toEqual([["library.js", 1]]);
    expect(panel.scopes.size).toBe(0);
  });
});
