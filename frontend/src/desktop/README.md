# `desktop/` — the desktop-client surface

This directory is the desktop surface: what Tender draws into Steam's desktop client. It is the peer of `bigpicture/`,
which holds the gamepad surface — the QAM panel and the patch into Steam's game-detail route. How it adapts Steam's
page, and the rules every change to that page follows, are in
[How the desktop surface adapts Steam's game page](../../../docs/architecture/desktop-dom-architecture.md).

- `index.ts` — `startDesktopSurface` / `stopDesktopSurface`: the one place that decides what the navigation watcher
  draws on a RomM game page, and what the surface offers the launch watcher.
- `desktopWindow.ts` — finding the desktop client window, and React's `createRoot`.
- `navigationWatcher.ts` — watches the desktop client's location and DOM, adapts Steam's game page and mounts the views
  it is given (`DesktopGamePage`); it imports no view.
- `watcher/` — what the navigation watcher adapts Steam's page with: `elementSelectors.ts` (finding Steam's elements),
  `fiberInspector.ts` (read-only Fiber reads), `restorationLedger.ts` (recording every change so it can be undone),
  `stickyPlayBarController.ts` (the play bar's pinned and glass states).
- `gameview/GameView.tsx` — what `index.ts` hands the watcher as the page's `gameView`: the page's cards in two columns,
  with `AboutDetails.tsx` and `EmulationSettings.tsx` in the left column, `SaveManagementCard.tsx` (with
  `DesktopSlotPanel.tsx` and `DesktopVersionHistory.tsx`) and `AchievementsCard.tsx` (with its searchable dialog in
  `AchievementsModal.tsx`, shared row and progress-status parts in `AchievementRowParts.tsx`, and modal-open bridge in
  `achievementsModalRequest.ts`, for games with a RetroAchievements ID; both cards share `DesktopConnectingRow.tsx` for
  server-connecting retry progress) in the right column, and `MigrationBlockedCard.tsx` taking the columns' place while
  a RetroDECK migration is pending (behaviour and cross-surface utilities in `../utils/` live in the doc linked above).
- `gameview/PlayButton.tsx` — what `index.ts` hands the watcher as the page's `playButton`: Tender's Play button, whose
  launch presses, Refresh Artwork, Refresh Metadata and Uninstall are `gameview/usePlayLaunch.ts`'s and DOWNLOAD's and
  the bar's its own, with PLAY and the game's menu (shared beside PLAY and DOWNLOAD) in `gameview/PlayStateButton.tsx`,
  a download's bar in `gameview/DownloadingButton.tsx`, and the disc and version selector and the play bar's badges
  beside it (`gameview/DiscSelector.tsx`, `gameview/PlayButtonBadges.tsx`). The button and the selector draw a version
  switch's wait with `gameview/SvgThrobber.tsx`.
- `launchPromptHost.tsx` — the dialogs for a start the launch watcher catches, offered through
  `utils/launchPromptRouter.ts` and each drawn into the desktop window in a React root of its own.
- `gameview/dialogs/` — those dialogs (`desktopLaunchPrompts`), the Play button's conflict walk and Stop dialog
  (`desktopResolveConflicts`, `desktopStopGameDialog`), the already-on-your-device dialogs a Download press opens
  (`desktopAdoptionDialogs`), the selector's unsynced-saves question (`desktopUnsyncedSavesDialog`), the Emulation
  card's BIOS replace and delete confirmations (`desktopBiosConfirmDialog` / `DesktopBiosConfirmDialog`), the Saves
  card's conflict prompt (`desktopSlotConflictDialog`), Delete Local Saves confirmation (`desktopDeleteLocalSavesDialog`
  / `DesktopDeleteLocalSavesDialog`), new slot dialog (`DesktopNewSlotDialog`), copy-to-slot picker
  (`desktopCopySlotDialog` / `DesktopCopySlotDialog`) and Delete Slot confirmation (`desktopDeleteSlotDialog` /
  `DesktopDeleteSlotDialog`), the frame prompt dialogs are drawn in (`DesktopDialog`, plus `useDialogFocusAndEscape`),
  `AskDialog`, the shape of one question, and `useDialogHost` / `DialogPortal`, which ask one from inside a component
  and portal dialogs into the desktop window's body.
- `gameview/styles.ts` — the play bar's glass and pinned colours, which `stickyPlayBarController.ts` applies, the cards'
  styles, the dialog frame's backdrop and buttons, the shapes the Play button's group and buttons start from, and the
  panel and entries of the menus that open under them, the game menu's and the selector's.

**Dev build only.** Every build but `build:desktop` leaves `desktop/` out, so CI and the release tarball ship none of it
([how](../../../docs/architecture/frontend-bundles.md#the-desktop-dev-build-dev-build-only)). How to run it is in
[Frontend dev loop](../../../docs/contributing/frontend-dev-loop.md#desktop-surface-dev-loop-dev-build-only).

It is checked all the same, and each check has its own reason: `pnpm lint` runs `eslint .` over the frontend package,
and `tsconfig.json` includes the whole of `src`, so a file here is linted and type-checked wherever it sits. Vitest is
the one to read carefully — it collects only `*.{test,spec}.{ts,tsx}`, so a plain module here runs in no test, but it
does fall inside the coverage include glob (`src/**/*.{ts,tsx}` in `vitest.config.ts`), which is what puts an untested
file on the coverage report.

The two are **peers, not layers**. They share data and logic and almost nothing visual: the same reads, the same stores,
the same vocabulary, drawn for a controller on one side and for a keyboard and mouse on the other.

## What this surface may import

- `../shared/` — UI that belongs to both surfaces
- `../api/` — the wire to the backend (endpoints and events)
- `../utils/` — shared logic and the module stores
- `../types/` — the shared wire and domain types

## What it may not

- Nothing here may import from `../bigpicture/`, and nothing there may import from here.
- Nothing in `../shared/` may import from here.
- Nothing here may import from `../qam/` or `../boot/`, which only `../index.tsx` and its test import.

Anything that turns out to belong to both surfaces moves **down** — UI into `shared/`, the rest into `api/`, `utils/` or
`types/` — never sideways. Enforced by `import-x/no-restricted-paths` in `eslint.config.js`, whose zones are held to
reporting by `../eslintBoundaries.test.ts`.
