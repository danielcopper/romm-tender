/**
 * The start-up check: did every search into Steam's own bundle find something?
 *
 * `@decky/ui` is not a component library. Almost everything the panel renders is
 * a SEARCH PREDICATE run over Steam's minified modules, and a predicate that
 * stops matching returns `undefined` with nothing thrown. React then renders
 * `undefined` as an element type and the panel dies mid-tree, or — worse —
 * renders a hole and says nothing. Steam's output has broken such lookups about
 * five times a year for four years, so this is the ordinary failure of a working
 * install after a client update, not a defect.
 *
 * `boot/` is Steam-specific throughout — what makes it so, and why nothing
 * should be built on it as general start-up code, is stated at `steamGlobals.ts`.
 *
 * **Why a check and not a try/catch.** An empty panel looks EXACTLY like "the
 * backend is not running", and those are two completely different faults with
 * two completely different fixes. The check exists so the panel can say which
 * one happened before it renders anything.
 *
 * **One name missing means one predicate went stale. All of them missing means
 * something more basic** — the globals bundle never ran, or Steam's modules were
 * read before they were complete. That difference is the single fact
 * that leads to a repair, so it is what `describeFailure` reports — together
 * with WHOSE copy of `@decky/ui` ran the stale predicate, which is not the same
 * in the two panel bundles and is answered by `searchingCopy.ts`.
 *
 * **Did every search answer, and may the panel mount, are two questions.** They
 * used to be one, and that spent the whole user interface on a decoration: a
 * missing `ControllerGlyph` was enough to take the panel off the air, in a
 * codebase where `WidePage.tsx` already draws `‹ Back` in its place. So each
 * entry states what its absence costs ({@link SteamLookup.absenceCost}), the
 * panel mounts when nothing that missed was needed to render it, and the miss
 * is written to the backend log and named by the notice on Main
 * (`startupMiss.ts`, `docs/architecture/qam-panel.md`, "Notices and homes").
 *
 * ## What this file can and cannot see
 *
 * **Nothing this check asks is answered by Steam's RUNTIME STATE.** Every entry
 * below reads Steam's modules or a global our own bootstrap installed — the same
 * modules in Big Picture and in the desktop client — and not what Steam has
 * mounted or focused. A name answered that way has no verdict to
 * give at the moment this runs and belongs in {@link ASKED_LIVE}, whose entries
 * are asked by their own consumers when they are needed.
 *
 * A name is checkable here only when its VALUE is the lookup's result. Two of
 * the names the panel imports are wrappers that `@decky/ui` always defines and
 * that reach their lookups inside, so they are truthy whether the lookup found
 * anything or not — checking one would be a green light with nothing behind it.
 * They are listed in {@link UNVERIFIABLE} with what makes each one opaque,
 * rather than left out, because a name that is absent from all four lists is the
 * only shape `steamModules.test.ts` fails on.
 */

import {
  ButtonItem,
  ConfirmModal,
  DialogButton,
  Field,
  Focusable,
  Menu,
  MenuItem,
  MenuSeparator,
  ModalRoot,
  Navigation,
  PanelSection,
  PanelSectionRow,
  ProgressBar,
  ScrollPanel,
  Tabs,
  TextField,
  Toggle,
  ToggleField,
  showContextMenu,
} from "@decky/ui";

import { DESKTOP_SURFACE } from "virtual:tender-desktop-surface";

import { AppDetailsRoute } from "../bigpicture/patches/installGamePagePatch";
import { ReactClient } from "../desktop/desktopWindow";
import {
  ControllerGlyph,
  ErrorBoundary,
  FriendsUIStore,
  NotificationStore,
  QuickAccessMenuBrowserView,
  QuickAccessMenuEmbedded,
  ToastRenderer,
  appActionButtonClasses,
  appDetailsClasses,
  basicAppDetailsSectionStylerClasses,
  playSectionClasses,
  quickAccessMenuClasses,
  toastClasses,
} from "../utils/deckyUiInternals";
import type { QuickAccessLoss } from "../utils/startupMissNotice";
import { clientUsesClass } from "../utils/steamScopes";
import type { SearchingCopy } from "./searchingCopy";
import type { MissedName } from "./startupMiss";
import { unreadSteamModules } from "./steamModuleHandover";
import type { SteamFeature } from "./steamInternals";

/**
 * What one name's absence costs.
 *
 * - `panel` — the panel cannot be trusted to render without it, so nothing
 *   mounts. This is the status quo answer, and staying here costs no evidence:
 *   it is what the check did for every name.
 * - `feature` — the panel renders whole and something OUTSIDE it is lost: a
 *   function the reader would otherwise have, with every page still intact.
 *   Which results are then readable on a page and which are not is answered
 *   in `docs/architecture/qam-panel.md`, "Notices and homes". Tender's Quick
 *   Access entry is one such function: without it the panel is whole and
 *   cannot be reached, and everything outside it still runs.
 * - `appearance` — the panel renders and only looks poorer, because the one
 *   place that reads the name already draws something else when it is missing.
 * - `diagnostic` — nothing a user can see changes at all. Every read of the
 *   name is a diagnostic that already prints `UNDEFINED` in its place, so what
 *   the absence costs is a debug line naming a class instead of the class.
 *
 * Moving a name off `panel` is what needs evidence, one name at a time: its
 * every consumer, read, and found either to cope with the absence or to be a
 * diagnostic. **`checkSteamModules`'s `!== "panel"` is the only reading of this
 * field that decides anything**: the other three are read only to word a miss —
 * the backend log prints each missing name's cost, and the notice on Main names
 * the losses of the `feature` and `appearance` ones and lists none for a
 * `diagnostic` one (`startupMiss.ts`). They are kept apart because they are
 * different questions, and a name that answered the wrong one would be hard to
 * catch later: a decoration whose absence a reader can see is not a name whose
 * absence nothing renders at all. None of the three keeps the panel off the
 * air, which is what the check asks separately
 * ({@link StartupReport.panelMayMount}).
 *
 * Nothing derives this. The type is the mechanism: the field is required, so a
 * new entry does not compile until somebody answers.
 */
export type AbsenceCost = "panel" | "feature" | "appearance" | "diagnostic";

/** One thing the panel depends on, and how to ask whether it is there. */
export interface SteamLookup {
  /** The name as the panel imports it — what the fallback page prints. */
  readonly name: string;
  /** `true` when the search behind it found something. */
  readonly found: () => boolean;
  /**
   * What this name's absence costs — see {@link AbsenceCost}.
   *
   * Required rather than defaulted, and the type is the whole of the mechanism:
   * a new entry does not compile until it says which it is, where a default
   * would let one arrive without anybody deciding.
   */
  readonly absenceCost: AbsenceCost;
  /**
   * Is this a name `@decky/ui` exports?
   *
   * It decides whether Decky's own copy of the package can be asked about the
   * name at all (`searchingCopy.ts`), and a wrong answer here is a sentence
   * about the wrong program: `SP_REACT` and the other two globals are installed
   * by a bootstrap rather than exported by anything, and `ControllerGlyph` is a
   * predicate `utils/deckyUiInternals.ts` runs itself because the package does
   * NOT export it — so `"ControllerGlyph" in DFL` is false for a Decky that is
   * perfectly in step with us.
   *
   * Written out rather than derived: what would derive it is a sweep of the
   * source for `@decky/ui` imports, which is a filesystem read and cannot
   * happen on a device. `steamModules.test.ts` runs exactly that sweep and holds
   * every flag here against it.
   */
  readonly deckyUiExport: boolean;
  /**
   * What the reader loses while it is missing, in the notice's words — named
   * for every entry whose cost is `feature` or `appearance`, which
   * `steamModules.test.ts` holds; the other two costs name none.
   */
  readonly features?: readonly SteamFeature[];
}

const truthy = (
  name: string,
  absenceCost: AbsenceCost,
  read: () => unknown,
  ...features: SteamFeature[]
): SteamLookup => ({
  name,
  found: () => Boolean(read()),
  deckyUiExport: true,
  absenceCost,
  ...(features.length > 0 ? { features } : {}),
});

/** The same question about a name `@decky/ui` does not export — see {@link SteamLookup.deckyUiExport}. */
const truthyUnexported = (
  name: string,
  absenceCost: AbsenceCost,
  read: () => unknown,
  ...features: SteamFeature[]
): SteamLookup => ({
  ...truthy(name, absenceCost, read, ...features),
  deckyUiExport: false,
});

/**
 * A member Tender reads by name off a class map, asked of the running client
 * (`docs/architecture/frontend-bundles.md`, "The class table").
 *
 * Asked only of a map that is there: a missing map is its own entry's miss, and
 * counting its members as well would charge a name of `@decky/ui`'s to Tender
 * ({@link searchOwner}).
 */
const classMapMember = <M extends object>(
  mapName: string,
  map: () => M | undefined,
  member: Extract<keyof M, string>,
  absenceCost: AbsenceCost,
  ...features: SteamFeature[]
): SteamLookup => ({
  name: `${mapName}.${member}`,
  found: () => {
    const classes = map();
    if (classes === undefined) return true;
    const className = classes[member];
    return typeof className === "string" && clientUsesClass(className);
  },
  deckyUiExport: false,
  absenceCost,
  ...(features.length > 0 ? { features } : {}),
});

/** The searches Tender's Quick Access entry rests on, named once for the check and for what is said of a miss. */
export const QUICK_ACCESS_LOOKUPS = {
  browserView: "QuickAccessMenuBrowserView",
  embedded: "QuickAccessMenuEmbedded",
} as const;

/**
 * The searches a toast is raised through, named once.
 *
 * Both {@link STEAM_LOOKUPS} and {@link notificationsMissing} spell them from
 * here: a second copy of any of them would leave the toaster's capability
 * answering for a lookup the check never asked about.
 */
export const NOTIFICATION_LOOKUPS = {
  renderer: "ToastRenderer",
  store: "NotificationStore",
  errorBoundary: "ErrorBoundary",
} as const;

/**
 * Every Steam search the panel depends on, asked one at a time.
 *
 * Each entry READS its value when the check runs, not when this module is
 * imported — which is why `truthy` takes a function and not a value. For
 * `@decky/ui`'s members the difference is theoretical: they resolve while its own
 * modules evaluate, which is before this module's body either way. For the three
 * React globals it is not. Those are installed by a separate bundle, and whether
 * that bundle has run by the time this one is imported is the injector's
 * business rather than this file's; a value captured at import would answer for
 * a moment nobody chose.
 */
export const STEAM_LOOKUPS: readonly SteamLookup[] = [
  // Steam's three React globals. Not `@decky/ui` lookups at all — these are
  // what `steamGlobals.ts` installs, and they are checked here because the
  // panel's failure when they are absent is indistinguishable from a stale
  // predicate, while the repair is completely different.
  //
  // **Only `SP_REACTDOM` can report missing from inside this bundle**: the other
  // two are read at module scope in its import graph, so a panel loaded without
  // one of them throws at import and this check never runs. They are listed
  // anyway because these three names are also what `GlobalsReport.installed`
  // answers for, which is what the injector reads before it imports the panel.
  truthyUnexported("SP_REACT", "panel", () => window.SP_REACT),
  truthyUnexported("SP_REACTDOM", "panel", () => window.SP_REACTDOM),
  truthyUnexported("SP_JSX", "panel", () => window.SP_JSX),

  // Steam's components, each one a predicate over its minified bundle.
  truthy("ButtonItem", "panel", () => ButtonItem),
  truthy("ConfirmModal", "panel", () => ConfirmModal),
  truthy("DialogButton", "panel", () => DialogButton),
  truthy("Field", "panel", () => Field),
  truthy("Focusable", "panel", () => Focusable),
  truthy("Menu", "panel", () => Menu),
  truthy("MenuItem", "panel", () => MenuItem),
  truthy("MenuSeparator", "panel", () => MenuSeparator),
  truthy("ModalRoot", "panel", () => ModalRoot),
  truthy("PanelSection", "panel", () => PanelSection),
  truthy("PanelSectionRow", "panel", () => PanelSectionRow),
  truthy("ProgressBar", "panel", () => ProgressBar),
  truthy("ScrollPanel", "panel", () => ScrollPanel),
  truthy("Tabs", "panel", () => Tabs),
  truthy("TextField", "panel", () => TextField),
  truthy("Toggle", "panel", () => Toggle),
  truthy("ToggleField", "panel", () => ToggleField),
  truthy("showContextMenu", "panel", () => showContextMenu),

  // Not truthiness: `@decky/ui` declares `Navigation` as an empty object and
  // fills it from a lookup inside a `try`, so a miss leaves an object that is
  // perfectly truthy and does nothing.
  { name: "Navigation", found: () => Object.keys(Navigation).length > 0, deckyUiExport: true, absenceCost: "panel" },

  // The class maps and the glyph, which `deckyUiInternals.ts` already types
  // honestly. A missing class map does not throw: every read is either
  // optional-chained or guarded by one that is — `qamExpansion.ts:50` is a
  // plain member read, reached only from the true arm of line 49's `?.` test.
  //
  // In the standalone bundle these entries always answer: one missing means a
  // Decky Loader whose copy lacks the name.
  //
  // What the absence costs is per map and is a table rather than a paragraph,
  // because a paragraph is summarised and a cell is checked. Every row below
  // was swept from every non-test module under `frontend/src/`; the enclosing
  // function is named because two of the maps do different things at different
  // reads, and a cell that named only the file would hide that.
  //
  // | Map | Read at | Falls back to | What its absence costs |
  // | --- | --- | --- | --- |
  // | `appActionButtonClasses` | every button branch of `CustomPlayButton` (`bigpicture/CustomPlayButton.tsx`), for `PlayButtonContainer` / `PlayButton` / `Green` / `Throbber` | the class is simply absent — dropped from the list (`.filter(Boolean)`), replaced by `""`, or left undefined where it is the whole of the prop | our own play and download buttons keep their shape and lose Steam's, so a box of ours no longer matches the ones beside it |
  // | `appDetailsClasses` | `InnerContainer` in `findInsertionPoint` (`bigpicture/patches/gameDetailPatch.tsx:90`); `AppDetailsOverviewPanel` in the patch handler `registerGameDetailPatch` installs (`:217`, and its debug line `:222`) | `findInsertionPoint` returns `undefined`; the wrapper takes `""` | `InnerContainer` is a mark on a node of STEAM's, so without it the handler finds no insertion point and returns the tree untouched — no Tender section on the game page at all. Without `AppDetailsOverviewPanel` the wrapper is still inserted, outside `InnerContainer`'s flex and scroll layout |
  // | `basicAppDetailsSectionStylerClasses` | `PlaySection` in an unnamed `useEffect` of `CustomPlayButton` (`CustomPlayButton.tsx:260`) and on our own row in `RomMPlaySection` (`bigpicture/RomMPlaySection.tsx:991`); also `dumpTree` (`gameDetailPatch.tsx:147-156`) | the effect does not call `hideNativePlaySection`; the row takes `""`; the dump prints `UNDEFINED` | the same member is both kinds at once: it names a node of Steam's for the hide, so Steam's own play section stays on screen beside ours, and a node of ours for the row's styling |
  // | `playSectionClasses` | `Container` in `dumpTree` alone (`gameDetailPatch.tsx:135-143`) | the dump prints `UNDEFINED` and skips the tree search it guards | one line of a debug dump that runs at most once per load names no class. Nothing a user can see |
  // | `quickAccessMenuClasses` | `TabGroupPanel` and `ActiveTab` at module scope (`utils/qamExpansion.ts`), the first for the selectors of the injected sheet, the second for `useWideQamPanel`'s effect; `ViewPlaceholder` and `Expanded` in `installQamWidthPatch` (`utils/installQamWidthPatch.ts:29-30`); `Title` in `buildEntry` (`qam/quickAccessEntry.tsx:151`), as the entry's heading | `TAB_PANEL_SELECTOR` becomes `PANEL_ID_SELECTOR`, the panel's id; `owningTabActive` defaults to true (the default argued just above it) and the `MutationObserver` is never constructed; `installQamWidthPatch` wraps nothing; the heading's `className` is `undefined` | the sheet matches the panel by id instead of by class, and the expansion is taken whether or not the page's own tab is the active one and is not re-synced on a tab switch — a leaked expansion the QAM-close and unmount paths still clear; the wide pages stay at Steam's narrow width, their right-hand part off-screen; and Settings › Updates counts its release as seen on whichever tab is active, while the menu is open. The heading is still drawn, unstyled, at body size |
  //
  // Three of the five block the panel, and that is the status quo rather than a
  // reading of the table: see {@link AbsenceCost} for what moving one off it
  // takes. The two that do not are the two whose every read is in
  // `gameDetailPatch.tsx`, which draws outside the panel.
  truthy("appActionButtonClasses", "panel", () => appActionButtonClasses),
  // Every read of it is on the game page, so its absence costs that page's
  // Tender section and leaves every panel page whole — the same loss, and for
  // the same surface, as the route below.
  truthy("appDetailsClasses", "feature", () => appDetailsClasses, "gamePage"),
  truthy("basicAppDetailsSectionStylerClasses", "panel", () => basicAppDetailsSectionStylerClasses),
  // The only one of the five maps that styles nothing at all — the table above
  // has its reads and what they cost. What is not in the table: it is a
  // `@decky/ui` export, which is what separates it from the glyph below. In the
  // coexistence bundle the map is DECKY's, so its repair is not Tender's to name.
  truthy("playSectionClasses", "diagnostic", () => playSectionClasses),
  truthy("quickAccessMenuClasses", "panel", () => quickAccessMenuClasses),
  // `@decky/ui` does not export the controller glyph at all —
  // `deckyUiInternals.ts` reaches it with a predicate of our own,
  // so it is our search in both bundles.
  //
  // The one name whose absence is cosmetic. Both its consumers draw something
  // in its place — `layout/WidePage.tsx`'s Back chip `‹ Back`, and
  // `EmulatorSelector.tsx` a key box naming L2 or R2 — so a miss costs those
  // button pictures and nothing else.
  truthyUnexported("ControllerGlyph", "appearance", () => ControllerGlyph, "buttonPictures"),

  // What a toast is drawn and pushed through (`utils/steamToaster.tsx`). All
  // three cost a `feature` and none costs the panel: with any one absent no
  // toast appears and nothing else changes — every sync, download and cleanup
  // runs; which results are on their page as well is answered in
  // `docs/architecture/qam-panel.md`, "Notices and homes". The toaster
  // declines to push at all while one is missing; why, and why the error
  // boundary is one of the three, is on `docs/architecture/frontend-bundles.md`.
  //
  // The renderer is a search of ours and the store is a global Steam
  // installs, so neither is a `@decky/ui` export. The error boundary is one.
  truthyUnexported(NOTIFICATION_LOOKUPS.renderer, "feature", () => ToastRenderer, "notifications"),
  truthyUnexported(NOTIFICATION_LOOKUPS.store, "feature", () => NotificationStore, "notifications"),
  truthy(NOTIFICATION_LOOKUPS.errorBoundary, "feature", () => ErrorBoundary, "notifications"),
  // The class names Steam draws its own notifications with. Without them the
  // toast still appears and still says what it says, in an unstyled box —
  // `utils/steamToast.tsx` reads every one of them optionally, so a miss costs
  // the layout and nothing else.
  truthy("toastClasses", "appearance", () => toastClasses, "notificationLook"),
  classMapMember("toastClasses", () => toastClasses, "ShortTemplate", "appearance", "notificationLook"),

  // The component Steam draws its game page's route with, which is where Tender's
  // own section is installed (`bigpicture/patches/installGamePagePatch.ts`). A
  // search of ours in both bundles.
  //
  // It costs a feature and never the panel: with it missing every page of the
  // panel renders and works, and what is lost is Steam's game page carrying no
  // Tender section — no play button of ours, no game info panel.
  truthyUnexported("AppDetailsRoute", "feature", () => AppDetailsRoute, "gamePage"),
  classMapMember("appDetailsClasses", () => appDetailsClasses, "InnerContainer", "feature", "gamePage"),
  classMapMember("appDetailsClasses", () => appDetailsClasses, "AppDetailsOverviewPanel", "feature", "gamePage"),
  classMapMember(
    "basicAppDetailsSectionStylerClasses",
    () => basicAppDetailsSectionStylerClasses,
    "PlaySection",
    "feature",
    "gamePage",
  ),

  // The component Steam draws its Quick Access menu with, which Tender's own entry
  // is installed into (`qam/installEntry.tsx`). A search of ours in both
  // bundles. It costs a feature rather than the panel: without it the panel is
  // built and cannot be reached, and the game page's section, the launch check
  // and the save sync around a game still run — the fallback page would take
  // those away and be just as unreachable.
  truthyUnexported(QUICK_ACCESS_LOOKUPS.browserView, "feature", () => QuickAccessMenuBrowserView, "quickAccess"),
  truthyUnexported(QUICK_ACCESS_LOOKUPS.embedded, "feature", () => QuickAccessMenuEmbedded, "quickAccessEmbedded"),

  // What losing any of these costs is on `docs/architecture/frontend-bundles.md`,
  // "The start-up check".
  truthyUnexported("FriendsUIStore", "feature", () => FriendsUIStore, "widePages"),
  classMapMember("quickAccessMenuClasses", () => quickAccessMenuClasses, "ViewPlaceholder", "feature", "widePages"),
  classMapMember("quickAccessMenuClasses", () => quickAccessMenuClasses, "Expanded", "feature", "widePages"),
  classMapMember("quickAccessMenuClasses", () => quickAccessMenuClasses, "ActiveTab", "feature", "widePages"),
  classMapMember("quickAccessMenuClasses", () => quickAccessMenuClasses, "TabGroupPanel", "feature", "widePages"),

  // React's client module among Steam's, which the desktop surface
  // mounts its own trees with (`desktop/desktopWindow.ts`). Asked only in the
  // build that carries that surface: in every other build the stamp folds this
  // entry away, and declaring the desktop modules free of side effects leaves
  // the search out with it (`frontend/rollup.config.js`).
  ...(DESKTOP_SURFACE ? [truthyUnexported("ReactClient", "feature", () => ReactClient, "desktop")] : []),
];

/**
 * Names the panel imports from `@decky/ui` that this check cannot answer for,
 * each with what makes it opaque.
 *
 * Listed rather than omitted: `steamModules.test.ts` sweeps every value the
 * panel imports from the package and fails on any name that is in none of this
 * list, {@link STEAM_LOOKUPS}, {@link ASKED_LIVE} and {@link PACKAGE_OWN}, so a
 * new import has to be classified before it can ship. Reaching what is behind
 * one of these would mean this check re-running the package's own predicate,
 * which is what it declines to do: a second copy of a predicate would answer
 * about itself rather than about the value the panel will use. One `@decky/ui`
 * body is copied in the tree — `utils/quickAccessVisible.ts`, which states why
 * at its own module — and it is not one of these lookups.
 */
export const UNVERIFIABLE: Readonly<Record<string, string>> = {
  DropdownItem:
    "an arrow function `@decky/ui` always defines; the lookup it reaches inside " +
    "(`DropdownItemInternal`) is module-private, so the export is truthy either way",
  showModal:
    "an arrow function `@decky/ui` always defines; the lookup it reaches inside " +
    "(`showModalRaw`, `dist/components/Modal.js:3`) is module-private, so the export is " +
    "truthy whether or not that search found anything",
};

/**
 * Names the panel imports from `@decky/ui` whose answer is Steam's RUNTIME
 * STATE, asked by their own consumers at the moment they are needed.
 *
 * Both answer with what they found and can find nothing, which is what keeps
 * them out of {@link UNVERIFIABLE}.
 *
 * What separates both from {@link STEAM_LOOKUPS} is the axis they search. Steam's
 * modules are the same in Big Picture and in the desktop client. What Steam has mounted and what has focus is neither — the
 * same question answers differently a second later — so a reading taken when the
 * injector evaluates this bundle answers for a moment nobody chose, and refusing
 * to mount the panel on it reports a fault that does not exist.
 *
 * `steamModules.test.ts` derives this set from `@decky/ui`'s own shipped source
 * rather than trusting the list, so a name whose implementation starts reading
 * the navigation trees cannot stay in {@link STEAM_LOOKUPS}.
 */
export const ASKED_LIVE: Readonly<Record<string, string>> = {
  findSP:
    "answers `window` when `document.title` is `SP` and otherwise searches the focus " +
    "controller's active (else last active) context for the `GamepadUI_Full_Root` / " +
    "`root_1_` navigation tree (`dist/utils/index.js`) — a context that carries no Big " +
    "Picture tree until Big Picture has been opened. Its consumers, and what each does when " +
    'it answers nothing, are on `docs/architecture/frontend-bundles.md`, "The start-up check"',
  getGamepadNavigationTrees:
    "the trees themselves: the focus controller's active (else last active) context carries " +
    "them, and answers `undefined` while it carries none (`dist/utils/index.js`) — the state " +
    "`findSP` above reads through. `utils/quickAccessVisible.ts` asks it when a wide page " +
    "renders, through `utils/deckyUiInternals.ts`'s honest-typed re-export, which is also the " +
    "import this check's own sweep reads; that moment is one the injector's reading cannot " +
    "stand in for",
};

/**
 * Names the panel imports from `@decky/ui` that are the package's own code.
 *
 * These are not searches into Steam's bundle and cannot go missing short of the
 * package itself failing to load, which is a different fault with a different
 * symptom — the bundle throws on import rather than rendering an empty panel.
 */
export const PACKAGE_OWN: Readonly<Record<string, string>> = {
  afterPatch: "the package's own patcher",
  beforePatch: "the package's own patcher, asked to run before the original",
  createReactTreePatcher: "the package's own tree patcher",
  findInReactTree: "the package's own tree walk",
  findModule: "the reader of Steam's module exports itself",
  findVar: "the reader of Steam's module scopes itself",
  findInTree: "the package's own walk over any object graph, here a fiber's `return` chain",
  getReactInstance: "the package's own reader of the fiber a DOM element is mounted from",
  getReactRoot: "the package's own reader of a mounted React root",
  GamepadButton: "a TypeScript enum, compiled into the bundle",
  injectFCTrampoline: "the package's own function-component patcher; it searches for nothing",
  moduleScopes:
    "the scopes of Steam's modules themselves — the Map every `findVar` reads, filled before the " +
    "package's components are evaluated. It is always a Map, so asking whether it is there answers " +
    "nothing; what an empty one costs is reported by the searches over it, each under its own name",
};

/** What the check found. */
export interface StartupReport {
  /**
   * Did every search find something?
   *
   * A report of the machine, and nothing follows from it on its own: some names
   * can be absent with the panel perfectly able to run. What may mount is
   * {@link panelMayMount}, and the two are separate fields because one field
   * answering both is what took the whole interface off the air for a glyph.
   */
  readonly everySearchAnswered: boolean;
  /**
   * May the panel mount?
   *
   * `true` while nothing that missed was needed to render it — including when
   * nothing missed at all. `false` is the fallback page: a name the pages
   * below are written against is not there, and a half-working panel acts on
   * what it cannot see.
   */
  readonly panelMayMount: boolean;
  /** The names that did not, in the order they are checked. */
  readonly missing: readonly string[];
  /**
   * The subset of {@link missing} that `@decky/ui` exports.
   *
   * These are the only names a copy of the package can be asked about, which is
   * what `searchingCopy.ts` asks Decky's. The rest of `missing` would answer
   * "not exported" for a Decky in perfect step with us.
   *
   * Empty while {@link missing} is not is therefore a statement in its own
   * right: nothing that missed was a search either copy of the package ran, and
   * {@link describeFailure} answers that before it asks whose copy anything
   * belongs to.
   */
  readonly missingPackageNames: readonly string[];
  /** How many searches were asked. */
  readonly checked: number;
  /** The files of Steam's modules the searches ran without, so that a miss says nothing about Steam. */
  readonly unreadModules: readonly string[];
}

/** Ask every search whether it found something. */
export function checkSteamModules(
  lookups: readonly SteamLookup[] = STEAM_LOOKUPS,
  unreadModules: readonly string[] = unreadSteamModules(),
): StartupReport {
  const missed = lookups.filter((lookup) => !lookup.found());
  return {
    everySearchAnswered: missed.length === 0,
    panelMayMount: missed.every((lookup) => lookup.absenceCost !== "panel"),
    missing: missed.map((lookup) => lookup.name),
    missingPackageNames: missed.filter((lookup) => lookup.deckyUiExport).map((lookup) => lookup.name),
    checked: lookups.length,
    unreadModules,
  };
}

/**
 * Every name *report* missed, with its absence cost and its losses, and how
 * many searches were asked, as `startupMiss.ts` words a miss. The costs are read
 * off *lookups* rather than carried on the report, which answers names.
 */
export function describeMissedLookups(
  report: StartupReport,
  lookups: readonly SteamLookup[] = STEAM_LOOKUPS,
): { readonly missed: MissedName[]; readonly asked: number } {
  const missed = report.missing.map((name) => {
    const lookup = lookups.find((candidate) => candidate.name === name);
    return { name, absenceCost: lookup?.absenceCost ?? "panel", features: lookup?.features ?? [] };
  });
  return { missed, asked: report.checked };
}

export function quickAccessLoss(report: StartupReport): QuickAccessLoss | null {
  if (report.missing.includes(QUICK_ACCESS_LOOKUPS.browserView)) return "missing";
  return report.missing.includes(QUICK_ACCESS_LOOKUPS.embedded) ? "may-be-missing" : null;
}

/**
 * Did any lookup a toast is raised through come back empty?
 *
 * Asked of the report rather than of the machine, so what the toaster is
 * recorded as able to do (`utils/notificationsHealth.ts`) and the log line say
 * exactly what the start-up check found — one reading, taken once. Both read
 * these NAMES rather than the `feature` cost, so an entry added at that cost for
 * something else cannot claim the notifications are what went missing.
 */
export function notificationsMissing(report: StartupReport): boolean {
  const names: readonly string[] = Object.values(NOTIFICATION_LOOKUPS);
  return report.missing.some((name) => names.includes(name));
}

/**
 * Which copy of `@decky/ui` the missed searches belong to — the one verdict,
 * worded separately by the page and by the log line.
 *
 * - `none` — nothing that missed is a name the package exports, so neither
 *   copy ran any of them.
 * - `tender` — our own bundled copy ran them.
 * - `disagreement` — Decky's copy does not carry a name Tender asks it for:
 *   two separately installed programs disagreeing about the package.
 * - `mixed` — some of what missed is the package's and some is not. Decky's
 *   copy carries every name asked of it and its searches for them still came
 *   back empty, so it is demonstrated stale; who the REST implicates depends on
 *   which name it is, and the two surfaces are not in the same position about
 *   that (see {@link describeFailure} and {@link describeSurvivedMiss}).
 * - `decky` — every missed search is one Decky Loader's copy ran, and that
 *   copy carries all of them.
 *
 * **Both surfaces read this rather than deciding for themselves.** They used to
 * branch on the same facts twice, and the copies had already drifted apart: the
 * log had the `mixed` case and the page did not, so on the page a missed
 * `SP_REACTDOM` beside any `@decky/ui` name fell through to `decky` and told
 * the user Decky's copy had run searches Decky ran none of. A verdict two
 * surfaces word is a verdict they cannot answer differently.
 *
 * The ORDER these are asked in is {@link searchOwner}'s, and is stated there:
 * this list is a vocabulary and nothing reads its order.
 */
export const SEARCH_OWNERS = ["none", "tender", "disagreement", "mixed", "decky"] as const;

/** One of {@link SEARCH_OWNERS}, which states what each answer means. */
export type SearchOwner = (typeof SEARCH_OWNERS)[number];

/**
 * Read the verdict off one report and one reading of the machine.
 *
 * **The chain below is a precedence, not a tally**: each line answers only what
 * the ones above it did not, so moving any of them changes what it answers.
 * Two of the orderings are decisions rather than consequences of the shapes.
 *
 * `none` is asked first because {@link STEAM_LOOKUPS} carries names `@decky/ui`
 * does not export at all ({@link SteamLookup.deckyUiExport}), and a miss
 * confined to those belongs to no copy of the package, so no line below may
 * name one.
 *
 * `disagreement` is asked before `mixed` because a name Decky's copy does not
 * export is a fact about the two INSTALLS, where a name it exports with an
 * empty value is a search result whose cause — Steam having moved what the
 * predicate looks for — is inferred. What makes that safe to word narrowly is
 * the repair rather than the wording: the sentence for it sends the reader to
 * update BOTH programs, so it covers whatever else went stale beside the
 * disagreement without having to claim the disagreement was all of it.
 *
 * The third ordering is the type's rather than this function's: only the
 * `decky` arm of {@link SearchingCopy} carries `carriesEveryName` at all, so
 * `tender` is answered before anything reads that field.
 */
export function searchOwner(report: StartupReport, copy: SearchingCopy): SearchOwner {
  if (report.missingPackageNames.length === 0) return "none";
  if (copy.owner === "tender") return "tender";
  if (!copy.carriesEveryName) return "disagreement";
  if (report.missingPackageNames.length < report.missing.length) return "mixed";
  return "decky";
}

/**
 * Decky Loader, named with the version it is running where that could be read.
 *
 * Every sentence below is complete without the version, which is why the
 * unreadable case is the bare name rather than a missing one: `_versionInfo` is
 * another program's internal and a newer Decky renaming it is exactly the skew
 * being diagnosed (`searchingCopy.ts`). A copy that is not Decky's has no
 * version to read and answers the bare name too. Both callers hoist this above
 * their switch, so every verdict asks and the two that name no program discard
 * the answer unread — which is what keeps the bare-name fallback harmless
 * rather than any branch declining to ask.
 */
const deckyName = (copy: SearchingCopy): string =>
  copy.owner === "decky" && copy.version !== null ? `Decky Loader ${copy.version}` : "Decky Loader";

/** Did the searches run without all of Steam's modules? Then no miss is evidence that Steam has changed. */
export const readIncompletely = (report: StartupReport): boolean => report.unreadModules.length > 0;

/** Nothing at all answered — the bootstrap's fault rather than a stale predicate's. */
const nothingAnswered = (report: StartupReport): boolean => report.missing.length === report.checked;

/**
 * The page's case sentence — what happened, in the reader's terms, and what to
 * do about it.
 *
 * Asked only where the panel may not mount, which is the moment that page
 * exists for; a miss the panel survives is worded by
 * {@link describeSurvivedMiss} instead, in the log.
 *
 * All of them missing is not "many predicates broke at once" — it is the
 * globals bundle never having run, or Steam's modules having been read before
 * they were complete. That answer is about the bootstrap rather than about either
 * copy of `@decky/ui`, so the searching copy does not enter it. The sentence
 * tells the reader Tender started before Steam was ready and to restart Steam;
 * that is the plain reading of the second cause only, and the first is not
 * ruled out by anything this check sees.
 *
 * Some of them missing is a stale predicate, and then whose predicate decides
 * the repair: {@link searchOwner} answers that, and this words each of its
 * answers for a user who is looking at a page instead of a panel.
 *
 * `none` names no program to update, and `mixed` names one for the package's
 * share of the miss only. {@link STEAM_LOOKUPS} carries names `@decky/ui` does
 * not export, and for the three React globals among them no update follows
 * from this branch: it keys on whose COPY ran a search, not on which program
 * installed a global — and in the standalone bundle a missing `SP_REACTDOM` is
 * `globals.js` never having run or the ReactDOM predicate in `steamGlobals.ts`
 * having gone stale, a load-order fault and a version fault behind one symptom
 * with different repairs. So `none` asks for a report, and `mixed` sends the
 * user after Decky Loader and asks for a report about what is left, naming no
 * party for it: that rest can be `ControllerGlyph`, whose predicate is ours, or
 * a global Decky Loader installed.
 *
 * `ControllerGlyph` never brings this page up by itself — its absence costs
 * appearance — so it arrives beside a name that does cost the panel. Beside a
 * global it is the `none` answer; beside a package name Decky's copy carries it
 * is `mixed`, and is that answer's rest. Its own sentence, naming a newer
 * Tender, is printed by {@link describeSurvivedMiss}.
 */
export function describeFailure(report: StartupReport, copy: SearchingCopy): string {
  if (report.panelMayMount) return "";
  if (readIncompletely(report)) {
    return (
      "Tender could not read all of Steam's interface this time. Restarting Steam is the first thing to try; " +
      "if this page comes back every time, please report it."
    );
  }
  if (nothingAnswered(report)) {
    return (
      "Tender started before Steam was ready. Restarting Steam is the first thing to try; " +
      "if this page comes back every time, please report it."
    );
  }
  const decky = deckyName(copy);
  switch (searchOwner(report, copy)) {
    case "none":
      return "Tender couldn't find the parts it needs from Steam. Please report this — the names below are what helps.";
    case "tender":
      return (
        "Steam has changed, and this version of Tender doesn't know its way around the new one yet. " +
        "Updating Tender should fix it."
      );
    case "disagreement":
      return (
        `Tender and ${decky} are out of step with each other: Tender asks Decky's shared part for ` +
        "things it doesn't have. Updating both to their current versions should fix it."
      );
    case "mixed":
      return (
        `Steam has changed, and ${decky} doesn't know its way around the new one yet. Updating ` +
        "Decky Loader fixes that part. If this page still appears afterwards, please report it."
      );
    case "decky":
      return (
        `Steam has changed, and ${decky} doesn't know its way around the new one yet. Tender ` +
        "shares that part with Decky, so it's affected too — and so are Decky's own menu and its " +
        "other plugins. Updating Decky Loader should fix all of it."
      );
  }
}

/**
 * Has the page's own sentence already asked the user for a report?
 *
 * The line under it comes in two forms and this chooses between them: where
 * the sentence has asked, the line only says where to send it, because asking
 * twice in two consecutive sentences reads as a stutter. The other form asks in
 * full and says "after the update" with no predicate of its own, which it may
 * do because every sentence that does not ask names an update
 * ({@link describeFailure}).
 *
 * `mixed` is why this is not the same question as whether the sentence names an
 * update: its sentence does both, so it takes the short line and the "after the
 * update" clause is carried by the sentence above it.
 *
 * Read off the verdict rather than off the sentence's own text, which a
 * rewording would flip in silence; `steamModules.test.ts` holds the two against
 * each other instead.
 */
export function sentenceAsksForAReport(report: StartupReport, copy: SearchingCopy): boolean {
  if (readIncompletely(report) || nothingAnswered(report)) return true;
  const owner = searchOwner(report, copy);
  return owner === "none" || owner === "mixed";
}

/**
 * Does the page's own sentence name updating Tender as the repair?
 *
 * Where it does — `tender`, and `disagreement`, whose sentence sends the
 * reader after both programs — the page offers the update that repairs it.
 * Where Decky Loader's copy ran the searches, the update that repairs them is
 * not Tender's to install; where nothing answered, the sentence asks for a
 * restart of Steam rather than for any update, whatever the verdict below it.
 */
export function sentenceNamesATenderUpdate(report: StartupReport, copy: SearchingCopy): boolean {
  if (readIncompletely(report) || nothingAnswered(report)) return false;
  const owner = searchOwner(report, copy);
  return owner === "tender" || owner === "disagreement";
}

/**
 * The sentence for a miss the panel survives — the log's, not the page's.
 *
 * The panel mounts, so the notice on Main says only that something is missing
 * and which losses follow: this line, after the names `startupMiss.ts` lists,
 * is the record of which search went stale and whose it was, and the next
 * reader of it is whoever is asked why a button lost its glyph, or why a debug
 * dump prints `UNDEFINED` where a class name belongs.
 *
 * A miss of something a toast is raised through ({@link notificationsMissing})
 * adds a sentence of its own ahead of the verdict, because what is gone there
 * is a whole function rather than a decoration. It names no repair — the
 * verdict sentence right after it does, and that one is right under every
 * answer, including the ones that name Decky Loader. Main carries the same fact
 * as a notice, which is what a user sees; this is what a log reader sees.
 *
 * It answers the same question the page answers — {@link searchOwner}'s, read
 * from the same verdict — rather than naming a repair of its own. It used to
 * name one unconditionally ("a newer Tender"), which was sound only while
 * nothing that could arrive here was a name the package exports.
 * `playSectionClasses` can now, and in the coexistence bundle the search behind
 * it is DECKY's, so that sentence would have sent the user after the wrong
 * program.
 *
 * Both surfaces answer every verdict; where they come apart is the REPAIR. On
 * `none` this line names one and the page names none at all: nothing that
 * missed is a name `@decky/ui` exports, so every one of them is a lookup Tender
 * makes itself and a newer Tender is the repair. The page names no update
 * there because the three React globals reach ITS `none`, and its verdict keys
 * on whose copy ran a search rather than on which program installed a global.
 * They cannot reach HERE — their absence costs the panel — and that is the
 * property `steamModules.test.ts` holds, rather than the short set of names it
 * happens to produce today. `mixed` is the other one: here it names a repair
 * covering both programs, where the page names Decky's and asks for a report
 * about the rest.
 */
export function describeSurvivedMiss(report: StartupReport, copy: SearchingCopy): string {
  if (report.everySearchAnswered || !report.panelMayMount) return "";
  const featureLost = notificationsMissing(report) ? "Tender's notifications are off. " : "";
  return (
    `${report.missing.length} of ${report.checked} searches into Steam's interface found nothing. ` +
    "Nothing that missed is needed to render the panel, so Tender has started. " +
    featureLost +
    (readIncompletely(report) ? describeUnreadModules(report) : describeSurvivedSearches(report, copy))
  );
}

const describeUnreadModules = (report: StartupReport): string =>
  `${report.unreadModules.length} of Steam's modules went unread in this load (${report.unreadModules.join(", ")}), ` +
  "so a miss says nothing about Steam: restarting Steam is the first thing to try.";

/** Whose searches missed, and the repair that follows — for {@link describeSurvivedMiss}. */
function describeSurvivedSearches(report: StartupReport, copy: SearchingCopy): string {
  const decky = deckyName(copy);
  switch (searchOwner(report, copy)) {
    case "none":
      return "None of them is a name @decky/ui exports — Tender looks these up itself, so a newer Tender is the repair.";
    case "tender":
      return "Tender ran these searches, so a newer Tender is the repair.";
    case "disagreement":
      return (
        `${decky}'s copy of @decky/ui does not carry some of the names Tender asks it for — two ` +
        "separately installed programs disagreeing about the package, whatever else went stale " +
        "beside it. Bringing both Tender and Decky Loader to their current versions is the repair."
      );
    case "mixed":
      return (
        `Tender ran some of them itself and ${decky}'s copy of @decky/ui the rest, so both went ` +
        "stale: a lookup of Tender's own missed, and so did a search Decky's copy ran. Bringing " +
        "both Tender and Decky Loader to their current versions is the repair."
      );
    case "decky":
      return (
        `${decky}'s copy of @decky/ui ran them, not Tender's own, so a newer Decky Loader is the ` +
        "repair — Decky's own interface and its other plugins are affected the same way."
      );
  }
}
