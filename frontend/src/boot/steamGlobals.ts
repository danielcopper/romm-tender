/**
 * Steam's React, ReactDOM and JSX runtime, installed by Tender.
 *
 * ## `boot/` is about STEAM, not about starting up
 *
 * This file is the entry point of `dist/globals.js` and the reason the directory
 * exists, so the statement about the directory lives here; `steamModules.ts` and
 * `StartupFailurePanel.tsx` point at it.
 *
 * Everything under `boot/` is specific to a frontend running **inside Steam's
 * own client**: this module searches the ES modules Steam's interface is built
 * from and writes `SP_REACT` / `SP_REACTDOM` / `SP_JSX`, three globals Steam
 * itself does not define; `steamModules.ts` asks whether a list of searches into
 * those same modules found anything, and `StartupFailurePanel.tsx` words the
 * answer for a user of the Quick Access menu.
 *
 * **So this is not a general start-up package and nothing should be built on it
 * as one.** There is no second frontend; if one ever arrives, the thing to reuse
 * is the idea of refusing to mount rather than any file here.
 *
 * ## What this module does
 *
 * The panel bundle maps `react`, `react-dom` and `react/jsx-runtime` onto those
 * three names, so without them it cannot load at all. This module finds them
 * among Steam's modules, and leaves what it searched for the panel
 * (`steamModuleHandover.ts`).
 *
 * **This is its own bundle (`dist/globals.js`), and that is not tidiness.**
 * `@decky/ui`'s component half reads React internals and runs its searches while
 * its own modules are evaluated, so it cannot sit in the import graph of the
 * module that creates the globals and fills the maps — ESM evaluates the whole
 * graph before any body runs. Only `@decky/ui/dist/module-system` is imported
 * here: the machinery without the components.
 *
 * **This bundle is never loaded beside a running Decky Loader**; which bundles
 * are loaded where is `docs/architecture/frontend-bundles.md`'s.
 *
 * **The predicates below are not ours to choose.** Decky Loader installs the
 * same three globals. `decky-globals-block.txt` beside this file holds its block
 * verbatim with its provenance and says why the two shapes have to agree, and
 * `steamGlobals.test.ts` reads BOTH files as text and holds the predicates
 * against each other — which is why each one is written inline here, in Decky's
 * own spelling, rather than lifted into a named constant that would read better
 * and compare worse.
 */
import { findModule, initModules, modules, processedModules } from "@decky/ui/dist/module-system";

import { leaveSteamModules } from "./steamModuleHandover";

/**
 * The window as this module has to see it: the three globals absent until
 * somebody installs them.
 *
 * `@decky/ui` declares all three on `Window` as always-present
 * (`dist/utils/react/react.d.ts`), which is the very claim this module exists
 * because it is false: Steam itself defines none of them. TypeScript cannot re-type an existing
 * global member through declaration merging, so the honest view is a local
 * interface and one cast, the same move `utils/deckyUiInternals.ts` makes for
 * the package's other always-present lies.
 */
interface SteamWindow {
  /** Steam's React. */
  SP_REACT?: typeof import("react");
  /** Steam's ReactDOM. */
  SP_REACTDOM?: unknown;
  /** Steam's JSX runtime, or the aliased stand-in built below. */
  SP_JSX?: { jsx?: unknown; jsxs?: unknown; Fragment?: unknown };
  /** Decky's own `@decky/ui` namespace. Present only when Decky has run in this context. */
  DFL?: unknown;
  /** Where the injector's bootstrap reaches this module's one function. */
  __TENDER_INSTALL_GLOBALS?: typeof installGlobals;
}

const w = window as unknown as SteamWindow;

/** What `installGlobals` saw and did — the answer its caller gets back. */
export interface GlobalsReport {
  /** Were all three already set when this ran? Then they were left as they are. */
  alreadyPresent: boolean;
  /**
   * Who set them — a fact about THIS module instance, not about the session.
   *
   * A second instance of this module (a re-import, a re-injection) finds the
   * globals set, finds no `DFL`, and answers `"unknown"` even where the first
   * instance installed them itself: nothing carries the attribution across
   * instances, and `"tender"` is returned only on the path that installs.
   * Measured on the device.
   */
  source: "decky" | "tender" | "unknown";
  /**
   * Which of the three are set now. Every key of it must be true or the panel
   * is not imported — the injector's bootstrap gates on the keys this object
   * carries rather than on a list of its own, so a fourth one added here is a
   * fourth one that has to be installed.
   */
  installed: { SP_REACT: boolean; SP_REACTDOM: boolean; SP_JSX: boolean };
  /** Steam's React version, when it could be read. */
  reactVersion: string | null;
  /**
   * The addresses of Steam's modules the walk could not import. For the backend's
   * log alone: whether a healthy load has some is not established, and the panel
   * would word every miss as Steam not having been read completely.
   */
  notImported: string[];
}

/**
 * Fill `@decky/ui`'s module maps from Steam's modules, install `SP_REACT`,
 * `SP_REACTDOM` and `SP_JSX` where they are not there already, and leave the
 * maps for the panel's bundle.
 *
 * `resolveModuleScope` answers the scope of the module a function was declared
 * in, which no page can read about itself: the injector resolves it over the
 * debugger (`backend/host/inject/module_scopes.py`). An answer of `undefined`
 * costs the searches that scope would have answered and nothing else, and
 * `unreadModules` names the files that got one.
 */
export async function installGlobals(
  resolveModuleScope: Parameters<typeof initModules>[0],
  unreadModules: () => readonly string[],
): Promise<GlobalsReport> {
  const alreadyPresent = Boolean(w.SP_REACT && w.SP_JSX && w.SP_REACTDOM);

  await initModules(resolveModuleScope);
  leaveSteamModules(unreadModules());

  w.SP_REACT ??= findModule((m) => m.Component && m.PureComponent && m.useLayoutEffect);
  w.SP_REACTDOM ??=
    findModule((m) => m.createPortal && m.createRoot) ||
    findModule((m) => m.createPortal && m.__DOM_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE);

  if (!w.SP_JSX) {
    const jsxModule = findModule((m) => (m.jsx && m.jsxs) || (m.jsx && Object.keys(m).length == 1));
    // The guard is what keeps a MISSED search from reporting as a hit: a
    // stand-in built unconditionally is `{ jsx: undefined, jsxs: undefined }`,
    // which is truthy, and the injector would import a panel whose module-scope
    // reads of `SP_JSX.jsx` throw. Decky needs none: its block reads
    // `jsxModule.jsx` bare and throws there.
    //
    // A module carrying `jsxs` is used as it stands; one without gets `jsx`
    // aliased into `jsxs`'s place, the stand-in Decky builds.
    if (jsxModule) {
      w.SP_JSX = jsxModule.jsxs
        ? jsxModule
        : { jsx: jsxModule.jsx, jsxs: jsxModule.jsx, Fragment: w.SP_REACT?.Fragment };
    }
  }

  const imported = [...modules.keys()];
  return {
    alreadyPresent,
    source: whoSetThem(alreadyPresent),
    installed: {
      SP_REACT: Boolean(w.SP_REACT),
      SP_REACTDOM: Boolean(w.SP_REACTDOM),
      SP_JSX: Boolean(w.SP_JSX),
    },
    reactVersion: w.SP_REACT?.version ?? null,
    notImported: processedModules.filter((address) => !imported.some((file) => address.endsWith(`/${file}`))),
  };
}

function whoSetThem(alreadyPresent: boolean): GlobalsReport["source"] {
  if (!alreadyPresent) return "tender";
  // `DFL` is Decky's own namespace and nothing else writes it.
  return w.DFL ? "decky" : "unknown";
}

// The injector's bootstrap calls this by name after importing the bundle and
// before importing the panel, and imports the panel only where the report says
// every global it names is installed.
w.__TENDER_INSTALL_GLOBALS = installGlobals;

export default installGlobals;
