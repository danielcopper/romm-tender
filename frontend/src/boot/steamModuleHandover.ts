/**
 * Steam's modules, searched once and handed from one bundle to the next.
 *
 * `globals.js` and `index.js` each carry their own copy of `@decky/ui`, and so
 * their own pair of the maps every search reads. The first fills its pair and
 * leaves it on the window; the second takes it into its own.
 */

import { modules, moduleScopes } from "@decky/ui/dist/module-system";

interface HandoverWindow {
  __TENDER_STEAM_MODULES?: {
    readonly modules: ReadonlyMap<string, unknown>;
    readonly moduleScopes: ReadonlyMap<string, unknown>;
  };
}

const w = window as unknown as HandoverWindow;

export function leaveSteamModules(): void {
  w.__TENDER_STEAM_MODULES = { modules, moduleScopes };
}

/** Does nothing where nothing was left: beside Decky Loader the maps are the ones Decky filled. */
export function takeSteamModules(): void {
  const left = w.__TENDER_STEAM_MODULES;
  if (left === undefined) return;
  for (const [file, module] of left.modules) modules.set(file, module);
  for (const [file, scope] of left.moduleScopes) moduleScopes.set(file, scope);
  delete w.__TENDER_STEAM_MODULES;
}
