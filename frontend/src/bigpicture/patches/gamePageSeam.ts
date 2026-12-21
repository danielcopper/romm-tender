/**
 * Where Tender's section joins Steam's game page — the half that is decidable
 * without Steam: which component the page's route draws, and what one render of
 * it is owed. Reaching Steam at all — the patcher, the live fiber tree — is
 * `installGamePagePatch.ts`, which no test can drive.
 *
 * The seam itself, and why the page component's own `type` is not it, is on
 * `docs/architecture/frontend-bundles.md`.
 */

/**
 * Where Steam's gamepad library renders the game page's route: the page's
 * component as the only child of the route at the library's root, handed a
 * `renderFunc`.
 *
 * The route names and the property name are Valve's own and survive minification;
 * `renderFunc` alone stands in ten places. The component itself is a mobx
 * observer, whose own source is the wrapper's and names nothing, so it is found
 * where it is rendered.
 */
export const APP_DETAILS_ROUTE_SITE = /Library\.App\.Root\(\),children:\(0,[\w$]+\.jsx\)\(([\w$]+),\{renderFunc:/;

/**
 * What one render of the route component is owed: its `renderFunc` wrapped, if
 * it has one and nobody has wrapped this props object yet.
 *
 * Answers whether it wrapped, which is what a test can read; in Steam the
 * answer is discarded and the wrapping is the whole point.
 *
 * **The props object is the identity, not the component.** Decky Loader's
 * router hook clones a route's child as `(props) => createElement(oType,
 * props)`, so beside a Decky the route component is handed a FRESH props object
 * on every render and a guard kept per component would wrap the first one and
 * no other. Beside no Decky the same object comes back until the router
 * re-renders, which the set absorbs.
 *
 * **Nothing is retained per props object.** The wrap installs a patch and that
 * patch is not kept: `@decky/ui`'s `createReactTreePatcher` caches its work per
 * original component type, so the cost of a second props object is a cache hit,
 * and a props object dies with the element it was made for. Keeping the patches
 * to undo them would keep every props object alive for the life of the JS
 * context, for an undo nothing calls (`installGamePagePatch`).
 */
export function wrapRouteRenderFunc(
  args: readonly unknown[],
  wrapped: WeakSet<object>,
  wrap: (props: object) => void,
): boolean {
  const props = args[0];
  if (typeof props !== "object" || props === null) return false;
  if (typeof (props as { renderFunc?: unknown }).renderFunc !== "function") return false;
  if (wrapped.has(props)) return false;
  wrapped.add(props);
  wrap(props);
  return true;
}
