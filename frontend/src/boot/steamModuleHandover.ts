/**
 * Steam's modules, searched once and handed from one bundle to the next.
 *
 * `globals.js` and `index.js` each carry their own copy of `@decky/ui`, and so
 * their own pair of the maps every search reads. The first fills its pair and
 * leaves it on the window; the second takes it into its own.
 */

import { modules, moduleScopes } from "@decky/ui/dist/module-system";

import type { BUNDLE_KIND } from "virtual:tender-bundle-kind";

interface HandoverWindow {
  __TENDER_STEAM_MODULES?: {
    readonly modules: ReadonlyMap<string, unknown>;
    readonly moduleScopes: ReadonlyMap<string, unknown>;
    readonly unreadFiles: readonly string[];
  };
}

const w = window as unknown as HandoverWindow;

let unreadFiles: readonly string[] = [];

/** The files of Steam's modules whose scope this bundle's searches ran without; none is known beside Decky Loader. */
export const unreadSteamModules = (): readonly string[] => unreadFiles;

export function leaveSteamModules(unread: readonly string[]): void {
  w.__TENDER_STEAM_MODULES = { modules, moduleScopes, unreadFiles: unread };
}

/** Throws in the standalone bundle where no scope was left; beside Decky Loader the maps are the ones Decky filled. */
export function takeSteamModules(kind: typeof BUNDLE_KIND): void {
  const left = w.__TENDER_STEAM_MODULES;
  if (kind !== "coexistence" && !left?.moduleScopes.size) {
    throw new Error(
      "None of Steam's modules could be read, so nothing the panel is drawn with was found. " +
        "Restarting Steam is the first thing to try.",
    );
  }
  if (left === undefined) return;
  unreadFiles = left.unreadFiles;
  for (const [file, module] of left.modules) modules.set(file, module);
  for (const [file, scope] of left.moduleScopes) moduleScopes.set(file, scope);
  delete w.__TENDER_STEAM_MODULES;
}
