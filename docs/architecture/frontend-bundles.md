# How the panel is built and loaded

What `pnpm -C frontend build` produces, why there are two copies of the same panel, and what has to have happened before
either can run.

## Four files, three of them code

| File                         | What it is                                                                |
| ---------------------------- | ------------------------------------------------------------------------- |
| `dist/globals.js`            | Steam's React, ReactDOM and JSX runtime, installed under `SP_*`           |
| `dist/index.js`              | The panel, with `@decky/ui` bundled inside it — **standalone**            |
| `dist/index-coexistence.js`  | The panel, taking `@decky/ui` from Decky's `DFL` global — **coexistence** |
| `dist/LICENSE-@decky-ui.txt` | `@decky/ui`'s LGPL-2.1 text, beside the bundles that carry it             |

They are three separate Rollup builds sharing no chunk, so the panel's own modules are transpiled and bundled twice,
once for each panel bundle.

`dist/` sits at the repository root rather than under `frontend/`, because it is the seam between the two halves: the
backend serves it as `<code_dir>/dist` (`os.path.join(directories.code_dir, "dist")` in `backend/main.py`) and must not
reach into the frontend's directory to find it. A host that located its own build output relative to `__file__` would be
the only part of the backend that knew the repository's layout. The frontend package writes one directory up to put it
there (`OUT_DIR` in `frontend/rollup.config.js`), `frontend/.size-limit.json`'s paths point up as well, and emptying the
directory is the `build` script's job (`rm -rf ../dist && rollup -c`) rather than any plugin's.

### The desktop dev build (dev build only)

`pnpm -C frontend build:desktop` (`frontend/rollup.desktop.config.js`) runs the same three builds with sourcemaps, and
gives the two builds of the panel one more transform (`insertDesktopSurfaceStart`,
`frontend/scripts/start-desktop-surface.mjs`): it rewrites `src/index.tsx` as it is bundled to import `./desktop` and
call `startDesktopSurface()` right after the panel's own `disownStrandedPruneLeases();`, and stamps both panel builds as
carrying the desktop surface (`virtual:tender-desktop-surface`), which is what lets the start-up check ask after what
only that surface reaches ([what the start-up check asks of them](#what-the-start-up-check-asks-of-them)). That is the
**only** way the desktop surface (`frontend/src/desktop/`) reaches a bundle — `pnpm build`, `build:dev`, CI, the
`mise run` dev tasks without `--surface` and the release tarball all ship without it. The transform anchors on that one
literal statement, and fails the build rather than finish it without the surface: when `index.tsx` holds the statement
other than exactly once, and when a build of the panel never reaches `src/index.tsx` at all. Nothing stops the surface:
a JS-context rebuild, not a teardown call, is what ends the panel, so the transform adds no stop call.

## Two panel bundles

`@decky/ui` is not a component library. Almost every member is a search over Steam's own minified modules, run while the
package is evaluated. The standalone bundle carries the package and is the one loaded on a machine without Decky Loader,
which is the normal case. A running Decky Loader has a copy of the package loaded, with Steam's modules resolved for it;
the coexistence bundle takes both from there, through `DFL`.

**A second copy never goes in beside a running Decky.** On the Steam client that kept its modules in a webpack registry,
importing the package a second time under a Decky that was already rendering took the whole Big Picture window down
([ADR-0037](../adr/0037-the-panel-ships-as-two-bundles.md) holds the measurements). Whether it does any harm on today's
client has not been measured, so nothing here relies on either answer and the rule stands.

**A runtime `if` cannot express this.** The package runs its searches at import, and ESM evaluates the whole import
graph before any set-up code in the importing module runs — there is no point at which the branch could stand. Hence two
artifacts.

**Which one is loaded is the injector's decision**, taken from the machine rather than from the window —
[how the panel gets into Steam](loading-the-panel.md#which-bundles-and-the-rule-that-cannot-bend). The file name is the
whole of the SELECTION mechanism: nothing in either bundle is consulted to choose it, and no runtime probe decides
anything.

Each panel bundle does, however, know which of the two it is. `frontend/rollup.config.js` serves
`virtual:tender-bundle-kind` once per panel build with that build's own answer inside, and two modules import it.
`frontend/src/boot/takeSteamModules.ts` decides with it whether a hand-over without Steam's modules is a failed load
([below](#steams-modules-and-their-scopes)). `frontend/src/boot/searchingCopy.ts` answers whose copy ran a search, for
the fallback page and the log line beside it, both from the single resolution `index.tsx` makes. Whose copy of
`@decky/ui` ran a search that came back empty decides which program the user has to update. It is stamped by the build
because a runtime probe cannot answer it: `typeof DFL !== "undefined"` is also true of a standalone bundle loaded on a
machine where Decky happens to be running, and the page would then credit Decky's copy with work our own copy did.
`check-bundle-shape.mjs` asserts each artefact's stamp, because rollup answers an unresolved import with a warning
rather than a failure.

`frontend/scripts/check-bundle-shape.mjs` fails when either bundle stops being what it is — when the standalone one has
lost the package or searches Steam's modules before it has taken them ([below](#steams-modules-and-their-scopes)), or
when the coexistence one has gained the package. It is a step of its own, `pnpm -C frontend check:bundle`, run after the
build by `mise run gate` and by CI; the build itself has no opinion. None of those is a build error on its own, and each
shows on a device rather than in CI.

## Steam's modules and their scopes

Steam ships its interface as ES modules (`https://steamloopback.host/*.js`), loaded as `script[type=module]` and as the
chunks those import. Only clients that do are supported; on an older one, whose modules sat in a webpack registry, no
panel is loaded.

Export names are minified, and most components are not exported at all: they are variables of the module that declares
them. So `@decky/ui` 5 searches two maps (`dist/module-system.js`):

- `modules`, each module's exports by file name, with what a CommonJS module wrapped in one answers under
  `<file>#cjs_<export>`;
- `moduleScopes`, each module's **scope** — the variables it declares or imports, by their minified names.

**A page cannot read a scope; a debugger can.** `initModules` walks the modules and asks a resolver for the scope of
each, handing it a function the module exports. That resolver is Tender's backend, over the debugger connection it
already holds ([how](loading-the-panel.md#reading-the-scopes-of-steams-modules)). No Decky Loader takes part.

**The walk happens once.** `dist/globals.js` runs it, takes Steam's React out of the maps and leaves the maps on the
window (`boot/steamModuleHandover.ts`). `dist/index.js` carries a second copy of the package with maps of its own, empty
ones; its first import (`boot/takeSteamModules.ts`) fills them from the window, before any module that searches is
evaluated. That order is what every search in the panel rests on, and it is asserted over the built file, not over the
source (`check:bundle`). In the coexistence bundle the maps ARE Decky's, so the hand-over finds nothing left on the
window and does nothing. In the standalone bundle a hand-over that is missing, or holds no scope at all, throws, and the
[load-failure card](loading-the-panel.md#the-load-failure-card) shows why: every search would answer nothing. The
hand-over also names the modules that went unread, for [the start-up check](#a-load-that-could-not-read-everything).

**What a scope shows has three limits.** It is a snapshot: a variable assigned later keeps its old value there. It holds
the module's exports, and otherwise only variables some function in the module uses. And a module whose scope could not
be read is missing from the searches
([what is logged of it](loading-the-panel.md#reading-the-scopes-of-steams-modules)).

Tender's own searches over the scopes:

| Search                                                     | How it is found                                                                   |
| ---------------------------------------------------------- | --------------------------------------------------------------------------------- |
| `AppDetailsRoute` (`bigpicture/patches/gamePageSeam.ts`)   | the one component rendered with a `renderFunc` under the route `Library.App.Root` |
| `ControllerGlyph` (`utils/deckyUiInternals.ts`)            | the one component rendered with a `button` and `bKnockout`                        |
| `ToastRenderer` (`utils/deckyUiInternals.ts`)              | the function that renders with `controller` set to `notification`                 |
| `FriendsUIStore` (`utils/deckyUiInternals.ts`)             | the object with `m_bQamFriendsExpanded` and `qamFriendsExpanded`                  |
| `QuickAccessMenuBrowserView`, `QuickAccessMenuEmbedded`    | the memo whose function spells the name                                           |
| `ReactClient` (`desktop/desktopWindow.ts`, dev build only) | the module that exports `createRoot`                                              |

The first two follow a name (`utils/steamScopes.ts`): the code that renders the component is found by property names,
which are Valve's own and survive minification, and the component is what that code's scope holds under the name it is
rendered by. Matches that lead to two different components are no answer: the pattern then no longer names one.

### The class table

`@decky/ui` 5 does not search for Steam's class maps. It ships a table of them (`dist/utils/classData/`), each list
marked with the build of Steam it was read from, and takes the newest one that is not newer than the running client's
`CLSTAMP`. Two things follow for the start-up check:

- **A class map is always there, and says nothing about the client.** After a Steam update that moved a class name, the
  table goes on answering with the old one, nothing throws, and what is styled or found by it is not. So for the classes
  a feature needs or whose loss is seen, the check does not ask the map: it asks whether the running client still uses
  the name, as a variable or written into a component (`clientUsesClass`, `utils/steamScopes.ts`). Those are the
  `classMapMember` entries of `boot/steamModules.ts`. `utils/qamExpansion.ts` asks the same question of `ActiveTab` and
  `TabGroupPanel` (`classInUse`), so a name gone stale takes its fallback too. The rest of a map can go stale
  unreported.
- **A client older than the oldest list has no table at all**, and `@decky/ui` throws while it is evaluated. Alone, that
  is a failed load and the [load-failure card](loading-the-panel.md#the-load-failure-card). Beside Decky Loader it is
  Decky's own load that fails, `DFL` never appears and the injector goes on waiting for it.

The table of 5.0.4 has one list. Its `toastClasses` names what Steam lays out an entry of the notification list with. Of
the Big Picture popup it names the box and not the classes of the text; of the desktop popup it names the classes of the
text and not the template they apply inside, nor their multi-line variant. Tender's popups carry
[styles of their own](#talking-to-the-backend) for their text.

## Steam's React, and why it is a separate file

Steam does not define `SP_REACT`, `SP_REACTDOM` or `SP_JSX`, and the panel build maps `react`, `react-dom` and
`react/jsx-runtime` onto exactly those names, so no panel loads without them. `globals.js` installs them; beside a
running Decky Loader they are Decky's.

`frontend/src/boot/steamGlobals.ts` installs them, from Steam's own modules. It is its own bundle because `@decky/ui`'s
component half reads React internals, and searches, while its modules evaluate, so it cannot sit in the import graph of
the module that creates the globals and fills the maps. It imports only `@decky/ui/dist/module-system`, the machinery
without the components.

**Whatever loads these has to load `globals.js` first.** Nothing in either file enforces the order; the panel simply
throws on its first React read if the bootstrap has not run.

**And `globals.js` is not loaded beside a running Decky**, which has installed the globals and resolved the modules
itself. Who loads which bundle is [the injector's](loading-the-panel.md#which-bundles-and-the-rule-that-cannot-bend).

**`GlobalsReport.source` is a fact about one module instance, not about the session.** A second instance of this module
— a re-import, a re-injection — finds the globals already set, finds no `DFL`, and answers `"unknown"` even where the
first instance installed them itself. Nothing carries the attribution across instances, and `"tender"` is returned only
on the path that actually does the installing.

### The one thing that must not drift

Decky Loader installs the same three globals, and both programs' interfaces read them. Decky Loader 4 writes all three
whenever it starts, over whatever is there — so when it starts after Tender, **Tender's panel goes on rendering through
the ones Decky chose**, and components rendered through two different Reacts do not work together. The two sets of
search predicates therefore have to find the same modules.

`frontend/src/boot/decky-globals-block.txt` holds upstream's block verbatim with its provenance (repo, the commit that
last touched the file, the commit it was read at, the date). `frontend/src/boot/steamGlobals.test.ts` reads both files
as text and compares the four search predicates, which global each answer is assigned to, and the JSX stand-in's keys
and aliasing. A failure there is a question — which of the two moved? — and never a test to adjust.

## The start-up check

A search predicate Steam has moved past returns `undefined` with nothing thrown. The panel then dies mid-tree, or
renders a hole and says nothing — and **an empty panel looks exactly like a backend that is not running**, which is a
completely different fault with a completely different fix.

So `frontend/src/boot/steamModules.ts` asks every search whether it found something, before anything mounts. Where what
missed is a name the panel renders with, the factory returns a fallback page and registers nothing at all: no route
patch, no launch interceptor, no event listeners, no shortcut relocation. A half-working panel acts on what it cannot
see, and nothing below the check is written to run without the components it was written against.

**The fallback page calls endpoints, and registers nothing either** (`frontend/src/boot/FallbackActions.tsx`). Where its
sentence names updating Tender as the repair — the `tender` and `disagreement` verdicts below, never where nothing
answered — it offers the update that repairs it: it asks for the due release check when it appears (`get_update_notice`,
which asks GitHub only with the check on and at most once a day) and reads the installer's record of an update that did
not go through (`get_update_outcome`), offers **Check for updates** (`check_for_update_now`, whatever the switch says),
and reads the install through `useUpdateInstall`, the poll Settings › Updates reads it with, in Settings' sentences. No
`update_install_progress` frame is listened for, so the attempt's progress arrives with the poll alone. On every verdict
it offers **Restart Steam**, refused while a game runs, as Sync's is (`utils/steamRestart.ts`). The release check's
answers and the installer's record stay on the page rather than in `utils/updateNoticeStore.ts` and
`utils/updateOutcomeStore.ts`, which the tab icon's update dot and the update toasts are drawn from, so this path shows
none of them. Once the panel is stranded — after the installer started, typically — the update's buttons go, Restart
Steam stays — it asks Steam rather than the backend — and the page says what the backend answered, and that an install's
result shows after the reload or restart it names.

**Nothing it asks is answered by Steam's runtime state.** Every entry reads Steam's modules or a global the React
bootstrap installed — the same in Big Picture and in the desktop client — and not what Steam has mounted or focused.
`findSP` is such a name: `@decky/ui` resolves it from `document.title`, or failing that from the focus controller's
active (else last active) context, which carries no Big Picture tree until Big Picture has been opened. A reading of it
when the injector evaluates the bundle answers for a moment nobody chose, and refusing to mount the panel on that answer
reports a fault that does not exist — which is what happened in the desktop client, measured on the device (#1945). So
it is classified as asked-live instead, and its consumers ask it when they need it and do nothing when it answers
nothing: the two in `utils/styleInjector.ts` when the play button mounts and unmounts on a game page, and
`utils/installQamWidthPatch.ts` when a wide page widens the panel.

That is also why no mode question arises in the check at all. Every entry is answered by something that does not differ
between Steam's two modes; `findSP` was the only one that did, and it has left the list. (Measured in the desktop client
of the webpack days, over the list as it then stood: twenty-eight of twenty-nine answered and `findSP` alone missed. The
desktop client's own surface is [#831](https://github.com/danielcopper/romm-tender/issues/831), and nothing here
branches on a mode.)

**Whether every search answered and whether the panel may mount are two questions**, and each entry states which one it
bears on through what its absence costs: the `panel`, a whole `feature` outside it, only its `appearance`, or only a
`diagnostic`. Blocking is the status quo, which costs no evidence to stay at; moving a name off it is a decision taken
per name, against each of its consumers. `ControllerGlyph` costs appearance — both its consumers draw something where
the glyph would be, `bigpicture/layout/WidePage.tsx`'s Back chip `‹ Back` and `bigpicture/EmulatorSelector.tsx` a key
box naming L2 or R2 — and so does `toastClasses`, whose every read is optional, leaving a toast that says everything it
says with less of Steam's look. `playSectionClasses` costs a diagnostic: its one read in the program is inside
`gameDetailPatch.tsx`'s one-shot `dumpTree`, which already prints `UNDEFINED` where the class name would go, so nothing
a user can see changes at all. `ToastRenderer`, `NotificationStore` and `ErrorBoundary` cost a feature: without any one
of them no toast appears at all, and every page, every sync and every download is untouched, and the
[notice on Main](qam-panel.md#notices-and-homes) names Tender's notifications among what does not work.
`AppDetailsRoute` and `appDetailsClasses` cost a feature for the same shape of reason on the other surface: the panel
renders whole and [Steam's game page](#tenders-section-on-steams-game-page) carries no Tender section. So do three
classes read off the maps for that section: `appDetailsClasses.InnerContainer`, which its place in the page is found by,
`appDetailsClasses.AppDetailsOverviewPanel`, without which it is drawn outside the layout Steam gives the page's
sections, and `basicAppDetailsSectionStylerClasses.PlaySection`, without which Steam's own play section stays beside
Tender's. So does `QuickAccessMenuBrowserView`, which Steam draws its Quick Access menu with and Tender's entry is
installed into (`qam/installEntry.tsx`, the search in `utils/deckyUiInternals.ts`): without it the panel is built and
cannot be reached, while the game page's section, the launch check and the save sync around a game still run — the
fallback page would take those away and be just as unreachable. So does `QuickAccessMenuEmbedded`, which Steam draws the
menu with where it keeps it inside its own window; which machines that is cannot be told from Steam's packages. So do
the three things the wrapper on Steam's QAM host reads (`utils/installQamWidthPatch.ts`,
[two widths](qam-panel.md#two-widths)): `FriendsUIStore`, the store whose flag it widens on, and
`quickAccessMenuClasses.ViewPlaceholder` and `quickAccessMenuClasses.Expanded`, the two classes it reads off that map.
The classes are asked of the running client, not of the map ([the class table](#the-class-table)). Without any of the
three the wrapper is never installed, every page renders and works, and the wide pages stay at Steam's narrow width with
their right-hand part off-screen. `quickAccessMenuClasses.ActiveTab` and `quickAccessMenuClasses.TabGroupPanel` cost the
same feature: without the first a wide page stays wide while another tab is open, without the second its styles reach
the panel by the start of its id instead. `ReactClient`, the desktop surface's search for React's client module
(`desktop/desktopWindow.ts`), costs a feature too, and is in the list only in the build that carries that surface
([the desktop dev build](#the-desktop-dev-build-dev-build-only)).

**Only one of the four costs decides anything.** `checkSteamModules`'s `!== "panel"` decides whether the panel mounts;
`feature`, `appearance` and `diagnostic` are read only to word a miss. They stay apart because they answer different
questions: a whole function the reader loses is not a decoration whose absence they can see, and neither is a name whose
absence nothing renders at all. Every entry at `feature` or `appearance` names what the reader loses in the notice's own
words — a label of `STEAM_FEATURES` (`boot/steamInternals.ts`), the closed table both checks share — and the other two
name none; `steamModules.test.ts` holds both directions. What the toaster can do is recorded off NAMES instead
(`notificationsMissing`, over `NOTIFICATION_LOOKUPS`, into `utils/notificationsHealth.ts`), so a future `feature` entry
for something else cannot claim the notifications are what went missing.

**Every miss writes one warning to the backend log** (`frontend_log`, at `warn`, so at the log level Error it is dropped
like any other warning), whether the panel mounts over it or the fallback page stands in its place (#2455 D1, D2):
`start-up check "Steam's modules": missed —`, then every missing name with its cost and its losses
(`ControllerGlyph (appearance: controller button icons)`), worded by `boot/startupMiss.ts`, the one wording the
[Steam-internals check](#what-the-start-up-check-asks-of-them) shares. Under the fallback page the line states how many
of how many were asked (`N of M missed —`) and the page's sentence follows the names; where the panel mounts, the line
states no count, because `describeSurvivedMiss`'s sentence after the names does: how many searches missed, that none of
them is needed to render the panel, and then the same question the fallback page answers — whose copy of `@decky/ui` ran
them. It used to name "a newer Tender" unconditionally, which was sound only while nothing that could reach it was a
name the package exports; `playSectionClasses` is one, and in the coexistence bundle the map is Decky's.

**A miss the panel survives also stands on Main**, as the one notice for everything the start-up checks missed
([notices and homes](qam-panel.md#notices-and-homes)): the losses of both checks, each once, and a request to report;
the names stay in the log. Where one of the two Quick Access searches missed, the panel — or the fallback page in its
place — and that notice cannot be reached from the menu that search is for, so the factory also raises one toast through
Tender's own toaster once Steam can show it (#2509 D10), on either branch — unless one of the three searches a toast is
raised through (`NOTIFICATION_LOOKUPS`) missed as well: then the
[load-failure card](loading-the-panel.md#the-load-failure-card) says it, with the names that missed. Where
`QuickAccessMenuEmbedded` alone missed, both say that the entry may be missing, since a machine that never draws that
menu loses nothing. The toast is drawn as a popup, which needs no `@decky/ui` component but `ErrorBoundary`, which is
one of the three; only the notifications-tab layout uses `Focusable`, and a toast without subtext, as this one is, is
not kept there — so the toast is raised under a fallback page that a missing `Focusable` brought up as well. A missing
`NotificationStore.ProcessNotification` is not one of the three: the three are the global and the two searches the
toaster is built from, and a member of the store is a Steam internal, asked by the Steam-internals check — which answers
only after the toast has been decided, so the toast is raised into a store that refuses it, and the toaster's own
warning reaches Steam's console alone.

A miss of one of those three adds one more sentence ahead of that verdict, because what is gone there is a whole
function rather than a decoration. It states the loss and names **no repair of its own** — the verdict sentence right
after it does, and that one is right under every answer. It has to be: `ErrorBoundary` is a `@decky/ui` export, so a
miss of it alone in the coexistence bundle is Decky's copy's search and the repair named beside it is a newer Decky
Loader.

### A load that could not read everything

A search over maps with a module missing says nothing about Steam. So the report carries the files that went unread
(`unreadModules`, off [the hand-over](#steams-modules-and-their-scopes)), and a miss in such a load is worded alike on
every surface: Steam could not be read completely this time, and restarting it is the first thing to try. The page, the
log line, the notice on Main and the toast then name no update and do not say that Steam has changed, whichever verdict
below would apply. A load whose searches all answered says nothing of it, whatever went unread. Beside Decky Loader the
modules are Decky's, and what it could not read is not known.

### Whose search it was

Both surfaces answer every verdict below; where they come apart is the **repair**. On `none` the log line names one and
the page names no update at all: nothing that missed is a `@decky/ui` export, so every one of them is a lookup Tender
makes itself, and a newer Tender is the repair. The page asks for a report there instead because the three `SP_*`
globals reach its `none` (below); they cannot reach the log line, because their absence costs the panel. **That is the
property `steamModules.test.ts` locks** — a non-blocking name `@decky/ui` does not export must be one Tender resolves
for itself, in one of the four shapes such a lookup is written in: a `findModule` or `findVar` call, a direct read of a
global off `window`, a `findComponentAt` search by where a component is rendered, or a member read by name off a class
map (`classMapMember`) — rather than the short set of names it produces today, which would go stale the moment a second
name moved. `mixed` is the other place they differ: the log line names a repair covering both programs, where the page
names Decky's and asks for a report about the rest, for the same reason.

The page names every search that came back empty, and distinguishes **some** of them missing from **all** of them. All
means something more basic than a stale predicate: the React bootstrap never ran, or Steam's modules were read before
they were complete. Neither is `@decky/ui`'s doing, so that one answer is the same in both bundles. The page words it as
Tender having started before Steam was ready, with restarting Steam as the first thing to try, which is the plain
reading of the second cause and does not rule out the first. The page uses no `@decky/ui`, because a page built out of
searches is the wrong thing to render when a search has missed — but for its buttons, which only Steam's own components
make reachable with the controller: Steam's `DialogButton` in a `Focusable` where neither of those two searches missed,
and plain buttons under a line asking for the touch screen otherwise, as Decky Loader's own error page has them
(`frontend/src/boot/fallbackButtons.tsx`, which `index.tsx` hands the page).

**Some of them missing has five answers, not one, because the predicates are not always ours.** Most belong to
`@decky/ui`, and the coexistence bundle runs Decky Loader's copy of it. `frontend/src/boot/searchingCopy.ts` decides
whose copy ran them, from the build's own stamp and one reading of Decky's namespace, and `steamModules.ts`'s
`searchOwner` turns that into ONE verdict, which `describeFailure` words for the page and `describeSurvivedMiss` for the
log line:

| Verdict        | Bundle      | What was read                                                                         | What the page says                                                                                                                  |
| -------------- | ----------- | ------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| `none`         | either      | no missed name is a package export                                                    | Tender could not find the parts it needs from Steam. **No update is named**; it asks for a report — see below.                      |
| `tender`       | standalone  | —                                                                                     | Steam has changed and this version of Tender does not know its way around it. **Update Tender.**                                    |
| `disagreement` | coexistence | a missed name is **not in** `DFL`                                                     | Tender and Decky Loader are out of step: Tender asks Decky's shared part for things it does not have. **Update both.**              |
| `mixed`        | coexistence | some missed names are not package exports, and Decky's copy carries every one that is | Steam has changed and Decky Loader does not know its way around it. **Update Decky Loader**; if the page persists, report the rest. |
| `decky`        | coexistence | every missed name is **in** `DFL`                                                     | The same, and Decky's own menu and its other plugins are affected too. **Update Decky Loader.**                                     |

**The verdict is read once and worded twice**, rather than branched at each surface. The page and the log line answer
the same question about the same machine, and when they each decided it for themselves the copies drifted: the log line
had the `mixed` case and the page did not, so a missed `SP_REACTDOM` beside any `@decky/ui` name fell through to `decky`
and told the user Decky's copy had run searches Decky ran none of.

**The order is a precedence, not a tally**, and `disagreement` is asked before `mixed` on purpose: a name Decky's copy
does not export is a fact about the two installs, where a name it exports with an empty value is a search result whose
cause — Steam having moved what the predicate looks for — is inferred; and bringing the pair to current repairs whatever
else went stale beside it. That is why its sentence does not claim the disagreement is the whole of what happened.
`frontend/src/boot/steamModules.test.ts` pins the precedence and the join — every verdict must reach a distinct sentence
on each surface, so a case one of them loses is reported rather than absorbed by its neighbour.

`mixed` settles both halves rather than neither, and its sentences say so. Decky's copy carries every name asked of it
and its searches for them still came back empty, so that copy is demonstrated stale in every `mixed` reading on either
surface. What the REST demonstrates is where the two surfaces part, and the locked property above is what decides it: a
non-blocking name the package does not export must be one Tender probes for itself, so on the log line the rest is
always Tender's own probe and that line names both programs. On the page it may be an `SP_*` global instead, which
belongs to no copy and has no update to name, so the page names Decky's and asks for a report about the rest, naming no
party for it: that rest can be `ControllerGlyph`, whose predicate is ours, or a global, which in the coexistence bundle
— the only one `mixed` arises in — Decky Loader has installed.

The `none` row is asked first and is about neither copy. Several of the names checked are not `@decky/ui` lookups at
all, and they come in three kinds: the three `SP_*` globals, which a React bootstrap installs; a global Steam installs
itself (`NotificationStore`); and the searches Tender runs for itself
([the table above](#steams-modules-and-their-scopes)) and the classes it asks the running client for. Which names those
are is not a list kept here: they are `STEAM_LOOKUPS`'s `truthyUnexported` entries, and the flag on each is what the row
reads. A miss confined to them belongs to no copy of the package, and the row names none. For the globals that is also
what stops a sentence sending the user after a program that did nothing: in the coexistence bundle the copy it would
name is Decky's, and Decky's copy ran none of these searches.

**The row names no update either, and the two kinds of name behind that are not in the same position.** For the globals
there is no repair to offer. Which program installed them on a machine running both now HAS an answer — the injector
loads `globals.js` only where Decky Loader is not serving, so beside a serving Decky those globals are Decky's
([how the panel gets into Steam](loading-the-panel.md#which-bundles-and-the-rule-that-cannot-bend)) — and **this page
does not read it**: the branch keys on whose copy ran the search, not on which program installed a global, so it still
names no update. In the standalone bundle having the answer would not settle it anyway: a missing `SP_REACTDOM` there is
either `dist/globals.js` never having run (a load-order fault) or the ReactDOM predicate in `boot/steamGlobals.ts`
having gone stale (a version fault, whose repair is a newer Tender), one symptom over two repairs. `ControllerGlyph` is
the opposite case. Its predicate is **ours in both bundles**, so "update Tender" is its correct repair, and this row
cannot say so — the price of keying the branch on whose COPY ran the search, which buying back takes a third axis, whose
PREDICATE, rather than a reworded row. What that costs is bounded, because the glyph reaches this row only **alongside**
a global, whose silence is right anyway: on its own it costs appearance alone and brings no page up, and beside a
package name it is the `mixed` row's unnamed rest rather than this one's. Its own sentence is the log line above.

`SP_REACTDOM` is the only name that can reach this row alone — `SP_REACT` and `SP_JSX` are read while the panel bundle
is being evaluated, so with either unset the bundle throws at import and the check never runs.

`window.DFL` is the package's own module namespace object, so `in` is what discriminates. It is put only about the names
that get past the `none` row — the package's own exports — because a Decky in perfect step with us carries none of the
other four, and asking would report a package disagreement on every miss. Those names are asked one at a time and the
first absent one settles it: one absent name is enough for `disagreement`, so the rest are never put. A name Decky's
copy does not export is a demonstrated fact about the two installs, where a name it exports with an empty value is a
search result whose cause is inferred, and the repair `disagreement` names covers both.

Every part of that reading is guarded and every guard falls the same way: no `DFL` to question, a `DFL` whose read
throws, a name the question itself throws on — none of them claims anything. An absence has to be demonstrated, and a
throw demonstrates nothing. The guards are not decoration: `definePanel`'s factory reads this before it returns
anything, so a throw would take the failure page and the log line with it and leave exactly the blank panel the check
exists to tell apart from a backend that is not running.

Decky's version enriches the sentence and is never required for it. It is read from
`DeckyPluginLoader.deckyState._versionInfo.current`, an internal field behind an underscore, and a newer Decky renaming
it is exactly the skew being diagnosed — so the whole path is guarded and a failure simply drops the version from the
sentence. `remote` beside it is release data about the published version and is never consulted: a release existing does
not mean this machine installed it.

**Two of the names the panel imports cannot be answered for**, and they are listed with the reason rather than left out:
`DropdownItem` and `showModal` are wrappers the package always defines, while the lookup each one reaches inside is
module-private, so the export is truthy whether or not that search found anything. `steamModules.test.ts` sweeps every
value the panel imports from `@decky/ui` and fails on a name that is in none of its four lists — a search this check
asks, a name it cannot answer for, a name answered by Steam's runtime state, or the package's own code — so a new import
has to be classified before it can ship.

**The runtime-state list is the one the test derives rather than trusts.** Which axis a name is answered on is a
property of `@decky/ui`'s implementation, not of our opinion about it, so the test reads it there: it walks the
package's shipped `dist/` for exported functions that reach `getGamepadNavigationTrees`, `getFocusNavController` or
`document.title`, following module-private helpers within a file — which is what carries `useQuickAccessVisible` through
its own `getQuickAccessWindow` — and then requires that set, intersected with what the panel imports, to be exactly the
list. Both directions, so a live name cannot be left off it and a search over Steam's modules cannot be parked on it.
What the sweep cannot see is a name that reaches those readers through an arrow export, a re-export, or another module's
helper: `showModal` is one, calling `findSP() || window` from `dist/components/Modal.js`. What the sweep cannot see it
says nothing about: such a name can sit in the checked list unflagged, which is the shape this cut removed by hand. What
the narrowness cannot do is put a search over Steam's modules onto the live list in silence — a name the sweep did not
derive fails the equality there.

Reading the package's own source needs a scanner rather than a regex, and `frontend/src/test-utils/jsFunctionScanner.ts`
is it: a brace inside a string literal is not structure, and `@decky/ui`'s `createPropListRegex` opens with `"const\{"`,
which sends a counting regex to the end of its file and credits it with every read below it, without anything failing.
The scanner skips strings, comments and regex literals, balances the parameter list, and throws on an opener it cannot
close instead of answering to the end of the file — an unterminated string is not judged on its own: inside a body it
still ends in that throw, at top level the scan simply ends. Regex literals are told from division by what significantly
precedes the `/`, and the limit that matters is that `)` and `]` are absent from that set, so a regex written directly
after a parenthesised expression would be scanned as code, with the same consequences its quotes and braces have
anywhere else. Nothing can see that from inside; against the installed package it is pinned by the sweep named "reads no
slash in the installed `@decky/ui` as division with a second slash after it on the line, which is the one shape the
regex heuristic cannot tell apart".

Those lists are about VALUES, and the `in` reading above is a different axis — but the two do not meet, because the `in`
question is only ever put about a name whose search missed, and the check asks none of the four names in those two
lists, so they are never among the missing. Asking `in` of them would be a check this tree does not have: whether
Decky's copy carries a name whose value this check never reads.

## Every Steam internal Tender reaches

The start-up check asks after the searches into Steam's modules, and a second check asks after the Steam internals
(below). A **Steam internal** is a name of Steam's client Tender reaches as a global or through one — `SteamClient`'s
calls, the stores and their members (those behind a cast of the window included), the overview objects' fields — or
spells as an address: routes of Steam's router and `steam://` URLs, the `SharedJSContext` target title and the
`steamloopback.host` origin. Valve promises none of them, and a Steam update that drops one breaks the feature built on
it without a word. They are named in one list, each with what its absence costs, in two halves: the panel's in
`frontend/src/boot/steamInternals.ts`, what the backend spells in Steam in `backend/domain/steam_internals.py`. The
panel's half is what the start-up check asks after; the two tests below hold both halves to the code.

Three things are not on it, because each has a home of its own:

- Steam's React tree and DOM: the desktop surface's fiber reads
  ([Fiber, read-only](desktop-dom-architecture.md#fiber-read-only-frontendsrcdesktopwatcherfiberinspectorts)), its
  selectors and the game page's `renderFunc`, which the invariant register covers in entries of their own
  ([desktop](invariants/desktop.md), [panel](invariants/panel.md)), and the render of Steam's QAM host the wide pages
  wrap ([two widths](qam-panel.md#two-widths)).
- Every search into Steam's modules, `@decky/ui`'s and Tender's own: the start-up check's lists classify them —
  `STEAM_LOOKUPS` asks after each it can answer for, the Quick Access entry's search for `QuickAccessMenuBrowserView`
  (`utils/deckyUiInternals.ts`) and, in the desktop dev build, the desktop surface's `ReactClient`
  (`desktop/desktopWindow.ts`) included; `UNVERIFIABLE` names the two whose value is truthy whatever their search found,
  and `ASKED_LIVE` the two answered by Steam's runtime state, which their consumers ask when they need them.
- Decky Loader's globals (`DFL`, `DeckyPluginLoader`), which are not Steam's.

**A path is Steam's own spelling, rooted at the global**, as the code reaches it at run time:
`SteamClient.Apps.AddShortcut`, `App.GetServicesInitialized`, `__mobxGlobals.allowStateChanges`. A member of a value is
named after where the value comes from: `.name` is a property, `()` the value a call answers (a promise unwrapped), `[]`
an element of an array, an iterable or a set, and `(param)` the value at a call's parameter, the argument Steam hands a
callback included — `appStore.GetAppOverviewByAppID().display_name`,
`SteamClient.Apps.RegisterForAppDetails(callback)(details).strShortcutExe`. The panel's typed paths are derived from the
type graph rather than written by hand: from Steam's roots — `steam.d.ts`'s globals, the properties of a window cast's
target, the window properties `@decky/ui` declares that `steam.d.ts` does not — each type is named after the first route
that reaches it: the shortest; among routes of one length, the one from the earlier root; from one root, the one through
the member declared first. So a path names the TYPE's route, not every site's: a value several routes hand out appears
once, under that first route. `unregister` is `SteamClient.Apps.RegisterForAppDetails().unregister`, although
`bigpicture/StrandedPanelCard.tsx` reaches it through `SteamClient.GameSessions.RegisterForAppLifetimeNotifications()`,
a route of the same length through a member `steam.d.ts` declares later.

**The panel's half is held to what the type checker resolves**, by `frontend/src/boot/steamInternals.test.ts` over
`frontend/src/test-utils/steamReach.ts`, in both directions. The scan builds one program over the shipped code and
resolves every property read, call, literal-keyed element access, destructuring and object-literal property written
where a Steam type is expected. A member counts when it is declared in one of three places:

- `frontend/src/types/steam.d.ts`'s globals — `SteamClient`, `appStore`, `collectionStore`, `SteamUIStore`,
  `__mobxGlobals` and the shapes they answer with;
- `@decky/ui`'s `dist/globals/` and the `Window` augmentation in its `dist/module-system.d.ts`, which declare Steam's
  other globals (`App`, …) with types of their own, so a reach typed by them compiles without `steam.d.ts` naming it;
- a shape the code casts the window to, with the types that shape names or extends within the cast's own file — which is
  how `NotificationStore`'s members, read by the toaster through `utils/deckyUiInternals.ts`'s types, are seen, and why
  a type of Tender's own inside such a shape (`api/host.ts`'s `ToastData`) is not.

A member whose type is an inline type literal is a container and is not listed; its members are. A type holding a
counted member that no route reaches fails the test by name. What a window cast reaches that is not Steam's — the React
globals Tender's bundle installs, Decky Loader's namespace, the DOM's observers — stands in `NOT_STEAM_INTERNALS` with
its reason. `steam.d.ts` is held the same way: a member it declares that nothing reaches fails, so what it declares is
what the code uses.

**`steam.d.ts`'s declarations are the ones in effect, and no error says so.** `@decky/ui` declares four of the same
globals (`SteamClient`, `appStore`, `collectionStore`, `SteamUIStore`) with types of its own, the two conflict, and
`skipLibCheck` (`frontend/tsconfig.json`) hides the conflict; the program takes the local one, wherever `@decky/ui`
comes in the program, because a script file's globals are merged before any `declare global` block. Decky's would win
once `steam.d.ts` stopped being a script — an `import` or `export` in it makes its globals local to it. The scan pins
that without being asked to: the code's reaches would then resolve into Decky's types, and three of its tests would fail
— a reach the list does not name, a listed entry nothing reaches, and a member `steam.d.ts` declares that nothing
reaches.

**A reach no type describes is listed by hand**, with `untypedIn` naming the files that make it: the readiness reads
`utils/steamReadyForToasts.ts` makes by string key and through `unknown`, `utils/runningApps.ts`'s coercion of the
running apps' fields, the routes of Steam's router (`/apprunning`, `/library/app/`), the `customimages` route and the
desktop client's window name. Such an entry is held only to every part of its path being spelled in code — an
identifier, or inside a string, template or regex literal, never a comment — in each file it names, which is weaker than
the scan: a new member read under one of those heads is not seen. Two shapes that make untyped reaches are found
mechanically instead: a cast of the window to a type with no members to read (a `Record`), and a route literal — a path
handed to a `Navigate` call, or a literal spelling `steamloopback.host`, `steam://` or `/library/app/`. Each must sit in
a file an untyped entry names.

**The backend's half is held over the syntax tree**, by `tests/domain/test_steam_internals.py`. Every string under
`backend/` but `_vendor/` and `native/` that names Steam, outside docstrings and logging calls, must be held in a
module-level constant an entry names; each such constant must spell its entries; and every property it reads must be an
entry's or one of its own JavaScript names. The `steam://` URL's path is taken from `domain/controller_focus.py` rather
than spelled, because that module is the one place it may be spelled.

What neither half can see is listed in the invariant register's entry
([Bundles and the start-up check](invariants/startup.md)), and neither checks what an internal does: a name Steam keeps
while it changes what the name answers is found on the device.

### What the start-up check asks of them

Every entry of the panel's half carries what its absence costs, on the start-up check's scale — `feature`, `appearance`
or `diagnostic`, and **never `panel`**, which the type forbids: the panel mounts whatever is missing, since a core
internal bringing up the fallback page would take away every feature that still works (#2509 D3). A `feature` or
`appearance` entry names what the reader loses, in the notice's words (`STEAM_FEATURES`); a `diagnostic` one names
nothing. Each entry also says how it is asked (`asked`):

- **`call`** — its static part must be a function, because the code calls it. The static part is the path up to its
  first `()`, `[]` or `(param)`: `appStore.GetAppOverviewByAppID().display_name` asks after `GetAppOverviewByAppID`,
  since a member of what a call answers cannot be looked at until the call is made.
- **`read`** — its static part must be there: the code reads it, or takes its elements
  (`collectionStore.userCollections[].Save` asks after `userCollections`).
- **`notAtStartUp`**, with the reason — nothing to look up: a route of Steam's router, the `customimages` address, the
  desktop client's window name; or a value that is Steam's runtime state — `collectionStore.deckDesktopApps`, which
  Steam fills after it starts, Big Picture's main window, which the desktop client does not have, and where the desktop
  client is.

Which leaves are `call` is not taken on trust: `steamInternals.test.ts` holds `call` to exactly the typed entries
`steamReach.ts` finds declared as something to call, and a path naming what a call answers to `call`, one naming an
element to `read`. An untyped entry's `asked` is held by nothing where its path ends at its static part.

`boot/steamInternalsCheck.ts` asks each static part once, from the global scope: absent — not held by the value before
it, `undefined`, under a value that can hold nothing, or behind a getter that throws — or, where it is a `call`, not a
function. A static part that missed is reported once, with the highest cost and every loss of the entries resting on it,
so the fifteen entries resting on `NotificationStore.ProcessNotification` make one name.

**Some internals are alternatives** (#2509 D13): the code falls back from one to another, so one alone missing loses
nothing. `App.WaitForServicesInitialized` and `App.GetServicesInitialized` (the services wait), and
`SteamUIStore.NavigateToRunningApp` with the `/apprunning` route Resume falls back to (`utils/runningGame.ts`) each name
one group (`oneOf`). A group none of whose members is there is a miss like any other, reported once, naming every
alternative, in the log and on Main. A member missing while an alternative is there, or while the alternative cannot be
asked at start-up — the route — is still logged under its own name, with the alternative standing in for it, and raises
no notice: the log stays whole, and the feature still works through the alternative. An entry outside a group is never
pulled into one, even on a static part a group's entry shares. `steamInternals.test.ts` holds that no group has a single
member; which entries are alternatives is read off the code by hand.

**It asks once Steam reports its services initialised** (#2509 D11) — `App.WaitForServicesInitialized()`, else
`App.GetServicesInitialized()`, the condition toasts wait on (`utils/steamReadyForToasts.ts`) — and not in the factory:
the panel is loaded the moment Steam reports its init finished (`App.BFinishedInitBeforeLogin`), and whether Steam's
stores are assigned by then is not established, so a check asked then could report a miss on every cold start. Past the
same 30-second deadline it asks anyway, and its log line says Steam was not ready. A miss writes one warning,
`start-up check "Steam internals": …`, in the shape the check of Steam's modules writes (`boot/startupMiss.ts`), and,
where the panel mounted, puts its losses on Main's notice — which can therefore appear after Main has mounted, and Main
subscribes to it. Under the fallback page it is asked too, for the log alone: the page has no notice to carry it, and
the log is complete whatever the user saw (#2455 D2). A failure of the check itself is logged as an error rather than
dropped.

**An entry only the desktop surface reaches is asked only in the build that carries it** (#2509 D12): it is marked
`devBuildOnly` — `steamInternals.test.ts` holds the mark to exactly the entries reached from `desktop/` alone — and the
check skips it unless the build stamp `virtual:tender-desktop-surface` says `true`. `frontend/rollup.config.js` serves
the stamp `true` only to `pnpm build:desktop`; every other build answers `false`, and there the desktop modules are
declared free of side effects, so `desktop/desktopWindow.ts`, whose `ReactClient` search runs at module scope and which
the check imports for its `STEAM_LOOKUPS` entry, is left out once the stamp has folded that entry away.
`frontend/scripts/check-bundle-shape.mjs` holds both release panel bundles to the stamp `false` and to carrying no
`createRoot` search.

### What the daily watch looks for in Steam's published client

**Once a day, and by hand, a job looks for every listed name in the client Valve publishes** (#2509 D4, D14):
`.github/workflows/steam-internals.yml` runs `scripts/watch_steam_internals.py`, which reads the backend's half by
import and the panel's from the JSON `frontend/scripts/steam-internals.mjs` prints, Node importing `steamInternals.ts`
by stripping its types. It fetches the Deck client's stable and public-beta manifests from Valve's client CDN
(`steam_client_steamdeck_stable_steamrt64`, `steam_client_steamdeck_publicbeta_steamrt64`) and the `steamui_websrc_all`
package each names, refuses a package whose SHA-256 is not the one its manifest states, and looks in every `.js` file of
it. A path is looked for by its shape:

- **An identifier path** (`.`, `()`, `[]`, `(param)`) is found when every name it spells is a whole identifier of that
  JavaScript. A `(param)` name is Tender's own and is not looked for, and a name inside a longer one does not count:
  `LaunchOptions` inside `AppProperties_LaunchOptionsSection` is no spelling of it.
- **An address** with no scheme (`steamloopback.host/customimages`) is found when its host and its route are each
  spelled.
- **Anything else** — a route, a `steam://` or `https://` URL, a window's name — is found when the whole of it is
  spelled with no letter, digit or underscore directly on either side: `/apprunning` inside
  `steam://open/apprunningcontrols` does not count.

A group (`oneOf`) is missing in a channel only when none of its members is found; a member missing beside one that is
found is written to the run's log and reported nowhere else. A path both halves list is judged once.

**A name Steam's own JavaScript never spells carries an exemption with its reason** — `notSpelledBySteam` on the panel's
entry, `not_spelled_by_steam` on the backend's: a binding only Steam's native side has
(`SteamClient.Browser.RestartJSContext`), a `steam://` URL Steam's JavaScript never spells, a route Steam's router
builds in a template, and three fields Tender reaches that nothing shows Steam ever had (#2509 D15). Such a name is
never reported missing; it is still looked for, so one both channels now spell is reported (below). An exempted member
of a group counts as found. Each half's list test holds that every exemption gives a reason.

**What it finds goes to one issue**, the open one labelled `steam-internals` (the job creates the label when it is
missing): an internal not found in a channel, named with what it costs and the manifest version checked, and an exempted
name both channels now spell, whose exemption is then no longer needed. With no issue open it opens one; with one open
it comments only when the finding — the paths missing per channel and the stale exemptions, not the manifest versions —
differs from the last one the issue records in its hidden `steam-internals-watch` marker. A run that finds nothing calls
GitHub not at all. A finding never fails the run (D4); a download that still fails after three tries of up to two
minutes each, a manifest the script cannot read, or a package that does not match its manifest fails the run and reports
nothing. Locally, `node frontend/scripts/steam-internals.mjs > panel.json` and then
`python scripts/watch_steam_internals.py --panel panel.json --dry-run` prints the issue's text instead of reporting it.

It is an early warning, not a proof: what a name search cannot see is listed in the invariant register's entry for the
list ([Bundles and the start-up check](invariants/startup.md)).

## Talking to the backend

`frontend/src/api/host.ts` is the one module the panel imports for what it gets from its host: `endpoint`,
`addEventListener`, `removeEventListener`, `definePanel`, `toaster` — beside the socket's word on a stranded panel,
below, and its word on each new connection (`onHostConnected`). It replaces `@decky/api`, which is no longer a
dependency, so nothing imports that package. `@decky/api`'s `routerHook`, Decky Loader's route installer, has no
counterpart here: Tender's section reaches Steam's game page through a seam of its own
([below](#tenders-section-on-steams-game-page)).

**Three of them are the wire.** `endpoint`, `addEventListener` and `removeEventListener` go through
`frontend/src/api/hostSocket.ts`, one WebSocket per bundle instance, on the protocol defined once on the other side in
`backend/host/protocol.py`. The port and the token are read off the URL this bundle was loaded from: the host mints
exactly that address, so they arrive with the code that needs them and cannot be stale.

Five properties are worth knowing before changing anything there:

- **A transport failure is thrown, never returned.** `error.reason` names something that went wrong _carrying_ a call;
  an endpoint's own failure is a perfectly successful transport and arrives inside `result` as
  `{success, reason,
  message}`. The frontend keeps them apart by throwing `HostTransportError` for the first, so it
  cannot reach a reader of the second. The second's `reason` is a `WireReason` (`frontend/src/types/reasons.ts`), held
  equal to the backend's reasons by `scripts/check_reason_parity.py`, whose docstring lists what stays out of it.
- **There is no timeout, deliberately** — what a call does while the socket is down, and why adding one is not a local
  change, is stated at the top of `frontend/src/api/hostSocket.ts`.
- **A dropped connection fails the calls that were already sent, and only those.** A frame still queued never left, so
  re-sending it is safe; one already on the wire may have run, and retrying it would repeat whatever it did.
- **A stranded panel fails everything, at once and for good.** A backend that refuses the panel as one an earlier
  process loaded closes its upgrade with a code of its own; the socket then stops reconnecting and fails every queued
  and later call with `stranded_panel`. `api/host.ts` hands the answer on (`strandedAnswer`, `onStrandedAnswerChange`,
  `recheckStranded`, `isStrandedPanelFailure`) — what it means and when the panel asks again is
  [loading-the-panel.md](loading-the-panel.md#what-the-stranded-panel-is-told).
- **Three kinds of endpoint answer are reworded on their way back.** A refusal for one of RetroDECK's findings
  (`reason: "retrodeck_finding"`, the finding beside it), and a save refused for an emulator source's finding
  (`save_shape_unsupported` or `saves_root_missing`, with the finding and the source's kind beside it), get the message
  Main's notice shows for that finding — or, for an emulator's own settings file, which Main never shows, a sentence
  naming the emulator (`withFindingSentence` in `frontend/src/utils/emulatorSourceWording.ts`) — so every press that
  refuses for it, the launch's own sync included, and a save surface's answer that a game's saves cannot sync
  (`get_save_setup_info`'s `sync_unavailable`, and `get_save_sync_availability` / `get_local_save_files`
  `available: false` in Big Picture's SAVES tab and, in the desktop dev build,
  `frontend/src/desktop/gameview/SaveManagementCard.tsx`, each carrying those same fields), read the same as the notice
  whichever endpoint answered. The backend's own sentence for a missing saves folder stands only in the toast after a
  game exits and in Sync All's line. A download refused for a platform with no system to use gets the sentence the
  platform's pages show (`withPlatformSystemSentence`). Every other answer comes back as it was sent. The suite stubs
  this module, so `api/host.test.ts` is where the rewording is pinned.

**The fourth thing `host.ts` hands out opens no socket and is the one the panel reaches the screen through.**
`definePanel` answers with the factory unchanged; `index.tsx` hands that factory to `frontend/src/qam/installEntry.tsx`,
which calls it exactly once and mounts what it answers with behind Tender's own Quick Access entry
([qam-panel.md](qam-panel.md) → The entry). The seam is arranged that way so this module stays the wire and reaches no
view — the declaration is all of it that belongs here. Under Decky Loader the call was Decky's; nothing else in the tree
makes it, so without that line the panel is built for nobody.

**The fifth reaches Steam instead.** `toaster` has no host answer, so it is Tender's own rather than a backend route:
`utils/steamToaster.tsx` pushes a notification into Steam's own `NotificationStore`, which then owns the popup window
and its animation, the queue behind it, the sound, and the entry left in the Quick Access notifications tab.

The toaster is two halves and the push is useless without the other one. Steam's renderer has no `case` for the type
these notifications carry; its `default` arm resolves to Steam's server-notification component, which reads fields our
payload does not have. So the drawing is put in front of that component before anything is pushed, and a toast the
drawing cannot be installed for is **logged instead of pushed**. Three lookups have to answer for that to work — the
renderer itself, the `NotificationStore` to push into, and `@decky/ui`'s `ErrorBoundary`, which keeps a throw inside our
own drawing from reaching the tree that draws everyone's notifications — and a miss of any one of them stops the push.

That component is patched by replacing `prototype.render`, and `@decky/ui`'s `injectFCTrampoline` — which is how Decky
Loader patches the same component — overwrites that property outright with no guard against a second application:
whoever applies it second orphans the first, in either order and in both bundles. So Tender never installs over a chain
it has not just read. It wraps whatever `render` it finds, and looks again before every push; a check at push time is
enough because a toast is drawn only after it is pushed, so no accessor trick and no observer is needed. A link it
replaces is retired as it goes, because whatever overwrote it may still delegate through it.

There are three layouts, chosen from the `location` Steam passes the renderer. Steam's own values, from the function
that turns the prop into a telemetry submethod name over `0 invalid, 1 gamepad, 2 desktop, 3 tray, 4 all, 5 push`: **1**
is the Big Picture popup, **2** the desktop-client popup and **3** the Quick Access notifications tab. Location 3 has a
second consumer, the desktop client's own notifications menu — but that menu skips client-sourced entries, which is what
a Tender toast is, so a kept toast is listed in the Quick Access tab and nowhere else. The Big Picture popup is a native
window of a fixed size that clips (innerWidth/innerHeight 321x81, `body { overflow: hidden }`, read over the debugger),
so it gets Steam's two-line short template and carries no subtext; the desktop popup and the tab entry carry one. An
unrecognised location falls back to the tab layout, which is the only one that imposes no size of its own. A toast is
**kept** in the tab only where it carries subtext — a popup shows one line of that at most, so there is something new to
read there; without one the entry would be a row the reader has to clear for nothing. In that entry the subtext wraps in
full: Steam's own rule for the line ends it after one line, or two in its multi-line variant, and a reason cut to two
lines was the thing the tab was chosen to avoid. The entry grows with it — Steam's template is a fixed 50 px, which a
wrapped subtext would run out of over the next row.

The entry in the tab is drawn with Steam's classes, from `@decky/ui`'s `toastClasses`
([the class table](#the-class-table)). The popups' text is not, because the table lacks a part of what Steam draws each
with. Inline styles in `utils/steamToast.tsx` lay it out with the values of Steam's stylesheet, read from the Stable
client (manifest 1797451042, `steamui/css/chunk~5ad53110ba.css`): the rules inside `kg8VJS07NZk-` for Big Picture and
inside `PqHuV1F7Sv8-` for the desktop client. The line heights of the desktop title and of its one-line body and subtext
are Tender's, since Steam sets none. A change of Steam's look does not reach these styles. The Big Picture popup takes
its box, 300 px wide and at most 60 px tall, from `ShortTemplate` and `TwoLine`; the desktop popup's box is drawn by
Steam's wrapper around the notification.

Every line that does not fit ends in an ellipsis. The Big Picture popup shows one line of title and two of body. The
desktop popup is a window of 283x70 px, 50 px of it inside the padding: one line of title and two of body, or one of
title, one of body and one of subtext where the toast has a subtext. The Quick Access tab shows the subtext of such a
toast in full, and its body on one line too.

The toaster does not reach Decky's loader API when one happens to be present, and what decides that is not purity: it
was the loader's own, and one that borrowed wherever it found one would behave differently on a machine running Decky
from one without — the difference this program exists not to depend on. The reference machine runs the loader
(`plugin_loader.service` active and enabled, `127.0.0.1:1337` listening), so such borrowing would show up there rather
than hide. The game-page seam below is the same rule applied to the other name the loader used to answer for. Tender's
own marker on a notification is deliberately not Decky's `decky`, for the same reason read the other way: two programs
marking their entries with one name would each draw the other's. What Decky Loader does here is read from its own
source, `frontend/src/toaster.tsx` on upstream `main`.

## Tender's section on Steam's game page

Steam's game page is not ours to compose: `bigpicture/patches/gameDetailPatch.tsx` swaps Steam's own app-details
overview panel for Tender's play section and game-info panel, on RomM shortcuts only. Where that patch is INSTALLED is
`bigpicture/patches/installGamePagePatch.ts`, and the seam it uses is the one thing about it worth reading twice.

The block itself is built by `bigpicture/patches/rommOverviewBlock.tsx`, inside the boundary the Quick Access panel uses
too (`shared/PanelErrorBoundary.tsx`): a throw while it renders leaves the game page standing, with the line "Tender
could not show this game's section." in the block's place and a `debugLog` entry carrying the failure and its component
stack.

**The seam is the route component's `renderFunc`, never the page component's own `type`.** Steam's gamepad router
renders the library route inline —
`<Route path="/library/app/:appid">{<RouteComponent renderFunc={renderPage} />}</Route>` — so the page is reached
through a prop rather than through a module export. The install puts a `beforePatch` on the route component's memo
`type`, reads the props React is about to render it with, and wraps `renderFunc` on each props object it has not seen.

Patching the PAGE component instead looks simpler and does not work beside Decky Loader. `@decky/ui`'s tree patcher
caches the wrapped component per ORIGINAL type (`dist/utils/react/treepatcher.js`, `handleStep`), and every later render
goes through that cached copy — whose chain bottoms out at whatever the page component's `type` was when the first
plugin wrapped it. So a patch installed on that `type` afterwards is never entered again, which is exactly the ordinary
case: Tender's backend starts after Steam has been running, so Decky's plugins have already wrapped the page. On the
`renderFunc` seam the two compose the way Decky's plugins compose among themselves — each side wraps whatever it finds
and caches its own copy — and the order the wrappers end up in follows from which program installed first.

**The props object is the identity.** Decky Loader's router hook clones a route's child as
`(props) => createElement(originalType, props)`, so beside a Decky the route component is handed a fresh props object on
every render; a guard kept per component, or per `renderFunc`, would wrap the first render and no other. Nothing is
retained per props object either: the tree patcher's own cache bounds the work to one wrap per original component type,
and a props object dies with the element it was made for.

**The component is found where Steam renders it.** It is exported under no name that lasts, and Steam wraps it as a mobx
observer, whose own source is the wrapper's. What identifies it is the router's code: under the route
`Library.App.Root()` it renders exactly one component with a `renderFunc` (`APP_DETAILS_ROUTE_SITE`, `gamePageSeam.ts`).
The name it renders it by is looked up in the scope of the same module ([how](#steams-modules-and-their-scopes)). The
patch goes on that one memo.

**The desktop client needs no gate.** Its library router renders the same route component with no `renderFunc` at all,
so the handler wraps nothing there — the same parity the old route patch had, since that one only ever ran on the
gamepad route. The in-game overlay routes render a different component again.

**A page that is already open is adopted.** React resolves a `memo` when it mounts and carries the resolved function on
the fiber, so patching the memo afterwards reaches nothing on screen. The install therefore walks the live fiber tree
from the host root's `current` fiber — not the fiber hanging off the container element, which can be the twin React is
not rendering — and, for every fiber whose `elementType` is the patched memo, points `type` back at the memo's own (on
the alternate too). The adopted fiber picks the patch up at its next render, which in practice is the next navigation.

**A miss costs a feature, not the panel.** The start-up check asks this search under the name `AppDetailsRoute` and it
is one of Tender's own in both bundles. With it missing every page of the panel renders and works and Steam's game page
carries no Tender section; `appDetailsClasses` costs the same thing, because every read of it is in that same patch. The
registration in `gameDetailPatch.tsx` logs a line of its own naming the game page, for whoever reads the log with the
game page in mind.

## Third-party package budgets

What a size cap on the panel is for is catching a large library slipping in — a whole icon set, a utility library
imported from its root. A cap on the whole bundle stops doing that once ordinary features have grown the bundle up to
it: every feature then raises it, and a library slipping in reads as one raise more. So the third-party code is budgeted
on its own, **per package and per bundle**, and the bundle's total is only a coarse net.

**What is budgeted** is every package under `node_modules/` that puts code into a bundle, separately in each of the
three bundles. The package a module belongs to is named by the last `node_modules/` segment of its path, a scoped one as
`@scope/name`. Its bytes are the UTF-8 length of its modules' code as Rollup rendered it into the bundle, after
tree-shaking. A package a build leaves external — React in all three, which the panel takes from the `SP_*` globals, and
`@decky/ui` in the coexistence bundle, taken from `DFL` — is not in that bundle and has no budget there.

**What is not budgeted** is the panel's own code: every module outside `node_modules/`, and the modules a plugin makes
up, whose ids start with `\0` — the bundle stamp above today, and `@rollup/plugin-commonjs`'s helpers and proxies once a
CommonJS package is bundled. It grows with every feature, and a budget per area of it would move the raise rather than
remove it. `frontend/.size-limit.json` watches it through the total instead — 1.5 MB raw for each panel bundle, 20 KB
for `globals.js` — which `pnpm -C frontend size` checks; that is the net for something large slipping into our own code.

**Where it lives.** The build records, for each bundle, the bytes per package and the SHA-256 of the bundle as written,
in `frontend/bundle-packages.json` (the `record-package-bytes` plugin in `frontend/rollup.config.js`). It is gitignored
and kept out of `dist/`, which `scripts/package.sh` ships whole. The budgets are `frontend/package-budgets.json`, bytes
per package per bundle. `pnpm -C frontend check:packages` (`frontend/scripts/check-package-budgets.mjs`) holds the one
against the other and fails, one line per problem, when

- a package puts more into a bundle than its budget there;
- a package is in a bundle and has no budget there;
- a budget names a package the bundle no longer carries;
- there is no record, a bundle has budgets and no record or a record and no budgets, or the record's digest is not that
  of the file `dist/` holds — a record older than the build is refused rather than judged.

It runs after the build beside `check:bundle`, in `mise run gate` and in CI.

**Adding a package** fails the check, naming the package, the bundle and its bytes. Give it a budget deliberately: an
entry under each bundle that carries it, at its recorded size plus about a tenth, rounded up. Raising a budget is the
same edit and reads the same in a diff: the package that grew, by how much. A package that leaves a bundle takes its
budget with it.

**`@decky/ui` gets about a quarter instead of a tenth.** A release of it can repair a Steam update that broke the panel,
and its update is meant to merge itself and ship as a fix
([Dependency management](../contributing/dependency-management.md#deckyui-ships-as-a-fix)). A repair is taken whatever
its size, so a tight budget has nothing to decide for this package and would only hold the repair back. The wider margin
lets a repair grow the package by up to about a quarter; a larger one still fails `check:packages`, and its two budgets
— `globals.js` and `index.js` — are raised by hand on the Renovate PR. Only a gross outlier is left to the bundle's
total in `frontend/.size-limit.json`, the coarse net above. The sizes the two budgets were set from are in
`frontend/scripts/package-budgets.test.mjs`. Most of the package in `index.js` is [the class table](#the-class-table),
which grows with every list upstream adds.

A package that joins a bundle also needs a `## <package>` section of its own in `THIRD-PARTY-NOTICES.md`, which
`scripts/check_third_party_notices.py` fails without. A package that leaves every bundle takes its section along, and no
check notices when it does not.

## What the tests here can and cannot see

The frontend suite replaces `@decky/ui` with a stub — a global mock in `frontend/src/test-setup.ts`, and one of its own
in many test files — so **almost no line of the real package executes in a test**: `steamGlobals.test.ts`,
`steamModuleHandover.test.ts`, `deckyUiInternals.test.ts` and `installGamePagePatch.test.ts` run its finders, its
patcher and its maps over scopes they build, and nothing runs its walk, its components' searches or its class table.
Everything about bundling and about whether Steam has what a search looks for is invisible to a green suite. That is why
the bundling half is checked against the built artifact instead, and why `index.test.tsx` supplies the start-up check's
answer rather than letting the stub produce one: under the stub almost every search answers `undefined`, exactly as a
Steam that had moved them would.

The same is true of the transport. `test-setup.ts` stubs `api/host` wholesale, so **no socket is opened anywhere in the
suite** and no line of `hostSocket.ts` runs through it; that module is covered by `hostSocket.test.ts` alone, against a
socket that file supplies. What neither reaches is the real wire: nothing here has ever carried a frame between this
code and `backend/host/`, and the first thing that will is the device.

## Related

- [How the panel gets into Steam](loading-the-panel.md) — which of these files is loaded, and by what.
- [ADR-0037](../adr/0037-the-panel-ships-as-two-bundles.md) — the decision, its measurements and the alternatives.
- [ADR-0045](../adr/0045-the-backend-reads-steams-module-scopes-for-the-panel.md) — why the backend reads the scopes of
  Steam's modules, and what of ADR-0037 it changes.
- [ADR-0036](../adr/0036-the-backend-hosts-itself.md) — the backend became its own process and serves these files.
- [QAM panel](qam-panel.md) — what the panel renders once it has mounted.
