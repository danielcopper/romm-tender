// coverage-exempt: a page that is already open is adopted through React's live
// fiber tree, which the test runner does not have; a suite would assert against
// a tree written for it and pass whatever Steam does.
/**
 * Putting Tender's section on Steam's game page.
 *
 * Which seam this installs on, and why it is not the page component's own
 * `type`, is on `docs/architecture/frontend-bundles.md`.
 */

import { afterPatch, beforePatch, getReactRoot, type GenericPatchHandler } from "@decky/ui";

import { findComponentAt } from "../../utils/steamScopes";
import { APP_DETAILS_ROUTE_SITE, wrapRouteRenderFunc } from "./gamePageSeam";

/**
 * The component Steam's gamepad library draws the game page's route with, or
 * `undefined` where the client carries no such place any more.
 *
 * Read by the start-up check, which reports the miss, and by the install below,
 * which is the only thing that can act on it.
 */
export const AppDetailsRoute: object | undefined = findComponentAt(APP_DETAILS_ROUTE_SITE);

/** One node of React's live fiber tree, reduced to what the adoption reads. */
interface Fiber {
  elementType?: unknown;
  type?: unknown;
  child?: Fiber | null;
  sibling?: Fiber | null;
  alternate?: Fiber | null;
}

function* fibersFrom(root: Fiber): Generator<Fiber> {
  const pending: Fiber[] = [root];
  for (let node = pending.pop(); node; node = pending.pop()) {
    yield node;
    if (node.child) pending.push(node.child);
    if (node.sibling) pending.push(node.sibling);
  }
}

/**
 * Make a game page that is already open pick the patch up, instead of leaving
 * it rendering through the component it mounted with.
 *
 * React resolves a `memo` when it mounts and carries the resolved function on
 * the fiber, so patching the memo afterwards reaches nothing already on
 * screen. That is React's own behaviour rather than `@decky/ui`'s, which
 * supplies the patcher and not the resolution — the same reason
 * `qam/installEntry.tsx` adopts an already-mounted Quick Access menu.
 *
 * The tree walked is the host root's `current` fiber and not the one hanging
 * off the container element: React double-buffers, and the fiber the element
 * carries can be the twin that is not being rendered.
 */
function adoptMountedPage(route: object): void {
  const host = document.getElementById("root");
  if (!host) return;
  const root = getReactRoot(host) as { stateNode?: { current?: Fiber } } | null | undefined;
  const current = root?.stateNode?.current;
  if (!current) return;
  for (const fiber of fibersFrom(current)) {
    if (fiber.elementType !== route) continue;
    const resolved = (route as { type?: unknown }).type;
    if (typeof resolved !== "function") continue;
    fiber.type = resolved;
    if (fiber.alternate) fiber.alternate.type = resolved;
  }
}

/** What an install answers with. */
export interface GamePagePatchHandle {
  /** Did anything get patched? `false` means no Tender section will appear. */
  readonly installed: boolean;
}

/**
 * Install `renderPatch` on the game page's route, and adopt a page that is
 * already open.
 *
 * The patch goes on the ROUTE component's `renderFunc` — reached by patching
 * the memo's `type` and wrapping the props React renders it with — rather than
 * on the page component the section is inserted into. Why the page component's
 * own `type` is the wrong seam is on
 * `docs/architecture/frontend-bundles.md`: a tree patcher caches the wrapped
 * component per original type, so once any program has wrapped the page
 * component, every later render goes through that cached copy and a patch
 * installed on the original is never entered again.
 *
 * Nothing takes the patch back, for the reason `qam/installEntry.tsx` gives
 * for its own. How a props object is wrapped, and why nothing is kept per
 * props object, is {@link wrapRouteRenderFunc}'s.
 */
export function installGamePagePatch(renderPatch: GenericPatchHandler): GamePagePatchHandle {
  if (AppDetailsRoute === undefined) return { installed: false };

  const wrapped = new WeakSet<object>();
  beforePatch(AppDetailsRoute, "type", (args: unknown[]) => {
    wrapRouteRenderFunc(args, wrapped, (props) => {
      afterPatch(props, "renderFunc", renderPatch);
    });
  });
  adoptMountedPage(AppDetailsRoute);

  return { installed: true };
}
