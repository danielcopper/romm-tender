// coverage-exempt: every line reaches Steam through `@decky/ui`, and the suite
// replaces that package wholesale — see the module docstring below.
/**
 * Putting Tender's entry into Steam's Quick Access strip, and keeping it there.
 *
 * **Nothing here is reachable from a test.** Every line reaches Steam through
 * `@decky/ui` — patching
 * the two renderers, and walking the live React tree of a menu that is already
 * mounted. The suite replaces `@decky/ui`
 * wholesale and can build no such tree, so a test here would assert against a
 * tree written for it and would pass whatever Steam does. What IS decidable
 * without Steam — which entry to put there, and what a render pass does to the
 * array it lands in — is `quickAccessEntry.tsx`, and that half is covered.
 * `bigpicture/patches/installGamePagePatch.ts` is exempt for the same reason
 * and is the game page's half of the same job, with the patch it installs
 * (`bigpicture/patches/gameDetailPatch.tsx`) exempt beside it.
 *
 * The rules this obeys, and why there is no unpatch, are stated on the module it
 * imports from.
 */

import { afterPatch, createReactTreePatcher, findInReactTree, getReactRoot } from "@decky/ui";
import type { PanelDefinition } from "../api/host";
import { QuickAccessMenuBrowserView, QuickAccessMenuEmbedded } from "../utils/deckyUiInternals";
import { getQamEntryPositionState } from "../utils/qamEntryPositionStore";
import { DISPLAY_NAME } from "../utils/toast";
import { buildEntry, syncEntry } from "./quickAccessEntry";

const RENDERERS = [QuickAccessMenuBrowserView, QuickAccessMenuEmbedded].filter((renderer) => renderer !== undefined);

/**
 * Make an already-mounted menu pick the patch up, instead of waiting for the
 * next remount.
 *
 * React flattens the renderer's `memo` wrapper when it mounts and carries the
 * resolved type on the fiber, so patching the memo afterwards reaches nothing
 * that is already on screen. That is React's own behaviour, read off its source
 * rather than `@decky/ui`'s, which supplies the patcher and not the flattening.
 * Decky adopts for the same reason.
 */
function adoptMountedMenu(): void {
  const host = document.getElementById("root");
  if (!host) return;
  const root: unknown = getReactRoot(host);
  if (!root) return;
  const node = findInReactTree(
    root,
    // eslint-disable-next-line @typescript-eslint/no-explicit-any -- Steam's React fiber; runtime shape is dynamic, no upstream types ship
    (fiber: any) => fiber?.elementType !== undefined && RENDERERS.includes(fiber.elementType),
  );
  if (!node?.elementType?.type) return;
  node.type = node.elementType.type;
  if (node.alternate) node.alternate.type = node.type;
}

/**
 * Build Tender's entry, put it in the Quick Access strip, and keep it there.
 *
 * Takes the FACTORY rather than a built panel, because calling it exactly once
 * is part of the contract `definePanel` describes: it registers Steam patches,
 * backend listeners and interceptors that are context-wide, and a second call
 * would install a second set of them.
 *
 * **There is no unpatch, and that is a consequence of how the panel is loaded
 * rather than an omission.** The injector plants `window.__tender_panel__`
 * before it imports anything and refuses to load the panel into a context that
 * already carries it (`backend/host/inject/bootstrap.py`); what clears that
 * marker is a JS-context rebuild, which takes this module, its patches, the
 * menu's tree and every tab array with it. So a second installation into a live
 * context is unreachable, and an unpatch would be a teardown nothing could ever
 * call.
 */
export function installQuickAccessEntry(factory: () => PanelDefinition): void {
  const entry = buildEntry(factory());

  const handler = createReactTreePatcher(
    // eslint-disable-next-line @typescript-eslint/no-explicit-any -- Steam's internal React tree; runtime shape is dynamic, no upstream types ship
    [(tree: any) => findInReactTree(tree, (node: any) => node?.props?.onFocusNavDeactivated)],
    // eslint-disable-next-line @typescript-eslint/no-explicit-any -- Steam's internal React tree; runtime shape is dynamic, no upstream types ship
    (_args: unknown[], ret: any) => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any -- Steam's internal React tree; runtime shape is dynamic, no upstream types ship
      const holder = findInReactTree(ret, (node: any) => node?.props?.tabs);
      if (Array.isArray(holder?.props?.tabs)) syncEntry(holder.props.tabs, entry, getQamEntryPositionState());
      return ret;
    },
    DISPLAY_NAME,
  );

  for (const renderer of RENDERERS) afterPatch(renderer, "type", handler);
  if (RENDERERS.length > 0) adoptMountedMenu();
}
