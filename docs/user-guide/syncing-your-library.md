# Syncing Your Library

Syncing fetches your RomM game library and creates Non-Steam shortcuts in Steam for every game. After syncing, your
games appear in the Steam Library with cover art, metadata, and organized into collections.

## How Sync Works

1. Tender fetches all ROMs from your RomM server (filtered by your enabled platforms)
2. For each ROM, a Non-Steam shortcut is created in Steam via the SteamClient API — no restart required
3. Cover art from RomM is applied as the portrait grid image
4. If you have a SteamGridDB API key configured, every game gets its icon, wide grid image and logo in the background
   after the sync, and its hero banner the first time its page is opened (see [Artwork](#artwork))
5. Metadata (description, developer, genres, release date) is cached and displayed in Tender's custom game detail panel
6. Steam collections are created per platform (e.g. "RomM: Game Boy Advance (steamdeck)")

## Starting a Sync

1. Open the QAM and find **Tender**
2. Tap **Sync** in the menu on the main page
3. On the **Sync page**, tap **Check for changes** and Tender works out what would change. When it lands you get a table
   of the changes; tap **Apply Sync** to start the run, **Refresh** to work out a fresh one, or **Cancel** to throw it
   away (with **Skip preview** switched on the button reads **Sync Library** instead, and the run starts straight away)
4. A progress bar shows the sync status — on the main page as one bar with a step counter, and on the Sync page with a
   row per platform
5. When complete, a toast reports what actually changed — the true delta, not the total in your library. It shows the
   number of shortcuts added and/or removed this run (e.g. "Sync complete — 42 added, 3 removed."), omitting a part that
   is zero. If nothing changed, it reads "Library up to date."
6. If the sync fails instead, a toast says so and why (e.g. "Sync failed — Server unreachable — check your URL and
   ensure RomM is running"). If you are on the Sync page when it fails, the same sentence also shows under its start
   button until you press that button again or leave the page. A preview that cannot be worked out shows its reason in
   the same place, without a toast.

## The Sync page

Everything about a sync lives on one full-width page, reached from **Sync** in the menu — and, while something is
happening, from the row that appears under the main page's status lines. The main page keeps the status lines, that one
row and **Cancel Sync**; every button that starts, resumes or applies a sync is on the Sync page, along with the change
list, the switches and the list of past runs.

**The change table.** One row per platform with something to change — named by the platform's name in RomM, as its Steam
collection is — with **New**, **Updated** and **Removed** counts, a row for your collections naming which were added and
removed, a row counting the per-platform Steam collections when that set changes, and a total. The two collection rows
say what changed on a second line and show a dash in the game columns, because they count collections rather than games
— so the counts above the total are all games and still add up to it. That means the total can read `0 0 0` when the
only thing that changed is which games are in a collection, so a line under it says what the columns cannot: "plus 1
collection added", "plus 2 platform collections changed". A long platform name is shortened with an ellipsis rather than
running into the counts beside it, and with a mouse, hovering the row shows the whole name. A platform that is no longer
synced but still has shortcuts to clear up is marked rather than hidden, so a removal never appears without saying where
it comes from. Under the table you get what the run covers, how long it should take, and the note about progress being
saved. If your server is too old to send the per-platform split, the page says so and shows the totals on their own
rather than inventing a breakdown.

**Three buttons end a preview**, and they sit above the table. **Apply Sync** starts the run. **Refresh** throws the
preview away and works out a fresh one against whatever your server holds now. **Cancel** throws it away and leaves it
at that. They are above the table rather than below it because the table can be as long as your library is wide, and
with a controller you reach a button by walking onto it one row at a time — under a table of fifteen platforms that is
fifteen presses. Apply Sync is also where the page opens, so it is the first thing under your thumb. The only other
thing that discards it is **Force Full Sync**, described below. While a preview is waiting the main page shows a
**Changes ready** row with its counts, and pressing that row opens this page with that preview rather than starting
over.

**While a sync runs**, the left of the page becomes the run itself: one bar for the whole run, and under it every
platform and collection the run plans to touch. A finished one shows what it added and updated, the one being worked
shows what it is doing and how far in it is, and the rest show what is waiting for them. That list scrolls on its own,
and the platform being worked is kept in the middle of it, so a run over sixteen platforms does not walk out of sight.
**Cancel Sync** sits just under the bar, above that list, so stopping a run is never more than a press or two away
however many platforms it covers. When the run reaches your collections, it reads all of them before it creates any of
their shortcuts: meanwhile the first collection's row shows it fetching, its bar filling as each collection is read, and
the collections after it still show waiting. While Tender is working out a preview there are no rows to show yet, so the
line names what it is fetching instead. If Steam reloads its interface mid-run the plan is gone for the rest of that
run: the bar, the counter and that line stand, and only if there is no line either does the page tell you the
per-platform detail is not available for the run.

**On the right** are **Skip preview** (now remembered between sessions), **Force Full Sync** behind a confirmation,
Steam's memory now and how much the last run added to it, and your last ten sync runs with when each started, what it
covered and how it ended.

**Force Full Sync** stays on the page whether or not you can press it, and the line under it tells you why when you
cannot: a run is going, the clear has already been made and is waiting for its next run, or no sync progress is
recorded, so there is nothing to forget. If a change table is up when you confirm it, that table goes — the clear has
just thrown away what the table was worked out against, so applying it afterwards would skip the very platforms the
clear asked to be re-fetched. Work out a fresh preview, or start the run. And if Tender could not read what has already
been synced, the button stays pressable and says so rather than going quiet: not being able to check is not the same as
there being nothing to clear.

![Tender QAM panel showing connection status, a Sync Library button with Skip Preview and Force Full Sync, and a menu of
Library, Settings and Data Management](../assets/screenshot-qam.jpg)

_This screenshot predates the current layout: syncing now has a page of its own, reached from the panel's **Sync** menu
entry, and the buttons above sit on that page rather than on the panel's first screen._

<!-- Screenshot: Sync in progress with progress bar -->

You can tap **Cancel Sync** to stop mid-sync — from either page. Games already added will remain. A cancelled sync never
removes any Steam collections — stale-collection cleanup only runs after a sync finishes in full, so cancelling can
never wipe the collections for platforms the run did not reach. If the cancel request itself does not get through, the
run is still going, so the panel keeps showing its progress with **Cancel Sync** ready to try again rather than offering
to start a second run on top of the first.

## Time estimate and progress

Before you start, the Sync page's change table shows what the run will add, update, or remove, and below it one line
with the run's coverage and estimated time (for example "Syncing 3 platforms · 2 collections · estimated duration 3
min"). The sync only touches the games that are actually new or changed — games that are already correct in your library
are skipped entirely, not re-processed — so a re-sync of a mostly-settled library is quick, and the estimate reflects
only that changed work. If you sync without previewing first, the estimate appears once the run starts as an **Estimated
time** line, shown as "up to X min".

Cover changes count too: if you replaced a game's cover on the server but nothing else changed, the page reads "No
shortcut changes — N cover updates" in place of the table and still offers **Apply Sync** — applying refreshes those
tiles without touching the shortcuts. A cover you set yourself in Steam, and one you chose from SteamGridDB in the
game's **ARTWORK** tab, is left as it is and not counted, and a sync does not bring the server's new cover later on its
own: setting the cover back to **Automatic** in the ARTWORK tab loads it — the cover's slot offers that even without a
SteamGridDB game or key — after asking before it replaces a cover set in Steam
([The ARTWORK tab](managing-games.md#the-artwork-tab)). A platform or a collection Tender has to read in full again
although none of its shortcuts change reads "No shortcut changes — recording what RomM has now." and offers **Apply
Sync** as well: applying records what RomM serves on that platform or in that collection, so the next sync can skip it
again. You see it once after an update that introduced this check, while every platform or collection is read in full
one time; after a game was deleted in RomM or an admin hid it from you, or after you hid one version of a game that
keeps another; after a game was changed in RomM in a way none of its shortcuts shows, such as a metadata edit or a
rescan, since the last sync or shortly before it; and after a sync that stopped before it finished. With **Skip
preview** on there is no preview to show it in: the sync records what RomM has now by itself. Only when there is truly
nothing to do does the page read "Everything is up to date."

A preview stays good for **30 minutes**, and it belongs to Tender rather than to the page you are looking at: you can
leave for the settings or a submenu, come back, and the same preview is still there with **Apply Sync** ready. That
holds while it is still being worked out, too — leave while Tender is comparing your library and come back, and you get
the progress for the comparison that is still running, then its table the moment it finishes, whether you were watching
or not. The Sync page says how long it has left — "expires in 26 min" beside the heading, counting down. If you leave it
past the half hour it says "expired"; the change table stays readable, **Apply Sync** greys out, and **Refresh** is what
moves you on. Nothing you were shown is discarded behind your back. Once it has expired the main page's **Changes
ready** row disappears, and **Refresh** works out a fresh preview in place of the old one.

That starting estimate is **skip-aware**: when the run is planned, Tender works out from what it recorded at the last
sync which platforms and collections it expects to skip wholesale, so they don't inflate the number — an incremental
re-sync of an unchanged library reads seconds, not the minutes a full first import would take. That guess cannot see
every change made on RomM since then, so it is only an estimate (the actual skip is decided per platform as the run
reaches it, and for every collection together once the run reaches the first one): a wrong guess can make the readout
run long or short for a moment, but it never changes what the sync actually does. Collections are skipped by the same
rules as a platform: if RomM still lists the same games in a collection and none of them changed since shortly before
the last sync started reading it, Tender skips it without re-listing its contents — so a large, collection-heavy library
re-syncs quickly. That holds for **Franchises** and **IGDB collections** too. When Tender does not skip a collection, it
asks RomM only for the collection's games on platforms you don't sync, since your enabled platforms already brought in
the rest. Another user's shared smart collection is the exception and is read in full, because which games it holds can
depend on who is asking.

The estimate also knows the **difference between adding a game and updating one**. Creating a shortcut is roughly three
times the work of refreshing one that already exists, and it also has to pull down a cover; updating an existing
shortcut does neither. So a re-sync over games your library already has is estimated at the cheaper update rate rather
than as though it were building your library from scratch — including a **Force Full Sync**, which re-applies every game
your platforms already hold but adds none, so its platforms are estimated at that cheaper rate too. One exception
remains: after a Force Full Sync, your **collections** are estimated at the dearer "adding" rate for that run. Tender
only knows which games are in a collection from the record it keeps when that collection last finished syncing, and
Force Full Sync deliberately wipes those records — so for that one run it can't tell that your collections' games are
already in Steam. The run itself is unaffected, and the estimate only ever reads too long, never too short. Cover
updates are counted on their own, so a run that only refreshes cover art is estimated from how many covers changed
instead of falling back to a fixed number.

Once the sync has been creating shortcuts for a few seconds, that "up to" ceiling is replaced by a **live countdown** —
"2 min left" — measured from the actual speed on your device and updated as the run proceeds. The countdown waits until
it has genuinely measured the apply speed before it appears: at the very start of a run Tender takes a one-off look at
the shortcuts already in Steam, which can take ten seconds or so on a large library, and readings taken across that
pause would make the first countdown read several times too long. Both the countdown and the progress counter show
**net** progress: they count the games this run actually needs to add or update (say "100/801"), not every game in your
library. It holds steady across the short pauses where the sync fetches the next platform's game list, rather than
jumping around. The main progress bar apportions its width the same way — a platform or collection expected to skip
takes no space, and a huge platform fills the bar in proportion to its real work instead of an equal slice per platform.
The one exception is a run that _opens_ with platforms that have nothing to add: those still refresh cover art, so they
would leave the bar sitting at empty for as long as they work. Each of them therefore claims an ordinary equal slice,
and the platforms that do have games to add fill the rest of the bar between them.

A few things worth knowing for a large library:

- **The progress bar advances through each phase.** For a large platform the sync first pulls the game list from your
  server page by page, then downloads cover art, then starts creating shortcuts; the line names what it is doing (e.g.
  "Fetching Game Boy Advance (page 12/62)" then "Preparing covers for Game Boy Advance"), and the bar now edges forward
  through the fetch and cover phases as well — not only while shortcuts are being created. A platform whose cost is
  mostly its cover pull no longer shows a bar that sits frozen until the very end, and the bar never jumps backwards as
  the phases hand over. When a platform's games are already up to date and only their cover art changed on the server,
  the line counts those cover updates as they apply — "Game Boy: covers 37/140" — instead of resting at a bare "0/0".
- **Cover art fills in as the run goes.** Covers appear on your library tiles progressively while the sync creates
  shortcuts, not only at the very end, so you can watch the library fill in. A few tiles may stay gray until the first
  time you open that game's page (or the next time Steam restarts) — that is expected and does not mean the cover is
  missing.
- **Progress is saved as it goes** — roughly every 200 games. If Steam crashes or you cancel partway through, the games
  already created are kept, and the next sync picks up where it left off instead of starting over.
- **Cancelling keeps finished games.** Everything added before you cancel stays in your library; cancelling never
  removes finished games (and never removes Steam collections).
- **Sleep is safe; keep it powered.** If the Deck sleeps mid-sync the run pauses and resumes on wake — it does not stall
  or lose progress. For a large first sync, plug it in so the battery lasts the whole run.
- **A very large sync may pause itself to protect Steam.** Steam holds every shortcut it creates in memory for the rest
  of the session, and that memory only frees on a Steam restart. A very large first import can approach that limit, so
  Tender watches Steam's memory and, when it gets close, pauses cleanly at a safe point rather than risking a Steam
  crash. If the preview expects this, it shows a blue note up front ("will likely pause partway to protect Steam's
  memory — normal for large syncs"). When a pause happens, the **main page** shows a short "Sync paused" notice with an
  **Open Sync** button, and the **Sync page** shows the full **blue card** — "Steam memory is full (2.3 GB). 1200 of
  2001 games done. Restart Steam, then Check for changes." — that stays until you resume, and a toast carries the same
  guidance when the pause happens. The card reports how far the run got, so you can see how much is left before you
  resume. Restarting Steam frees the memory and the resume finishes the job. Once you've restarted, the card notices on
  its own — it changes to "Steam memory is free again (0.4 GB). 1200 of 2001 games done. Press Check for changes to
  continue." and drops the restart button, so you know a resume will actually work now rather than pausing again.
  Nothing is lost, and you are never forced out of what you were doing. After a big run finishes with memory still high,
  a **yellow card** on the Sync page recommends a Steam restart before your next large sync; it clears itself once you
  restart.
  - **The card names whichever button is actually there.** That is why the quotes above say "Check for changes": it is
    what the button reads with **Skip preview** off, which is the default. Switch Skip preview on and the same card
    reads "Restart Steam, then Resume Sync." — it always names the button standing under it. If you press **Force Full
    Sync** while a paused run is showing, there is no longer anything to resume, so with Skip preview on the card drops
    back to **Sync Library** ("Restart Steam, then Sync Library.", or "Press Sync Library to start over." once memory is
    free). It also drops the "1200 of 2001 games done" sentence there, because that head start is exactly what the
    force-clear discarded: the next run does all of it again. When a change table is already up, the button it names is
    **Apply Sync**, because that is the one on the page.
- **Tap "Restart Steam now" to free the memory.** Both cards include a **Restart Steam now** button, on the Sync page.
  It restarts the Steam client (Steam closes and reopens) — the reliable way to reset its memory — and you can Resume
  Sync once it comes back. The button is disabled while a game is running (a restart would close your game), so close
  your game first; it is also unavailable while a sync is actively running.
- **The Sync page shows Steam's current memory.** A **Steam memory** reading sits under Options beside the last run's
  growth, so you can see how close Steam is to its limit at a glance (it's hidden only if the reading can't be taken);
  while a sync is running it refreshes every few seconds so you can watch the number climb. The number is colour-coded —
  green when there's plenty of headroom, yellow as it gets high, red once it's near the limit where syncs pause. It is
  on the Sync page and nowhere else, next to the buttons it is about; what the main page carries is the "Sync paused"
  notice that points you here.

## Resuming an interrupted sync

Because progress is saved as the sync goes, a run that does not finish is never wasted — you just run sync again to
complete the job.

- **The main page tells you when the last run didn't finish.** The **Last sync** line normally shows when the last full
  sync completed. If your most recent run ended early, a second line reports how it ended and when — "interrupted 3h
  ago" if a crash or a Steam reload stopped it, "paused 10m ago" if the memory guard paused it, or "cancelled 10m ago"
  if you tapped Cancel Sync — so a partial run that still added hundreds of games never reads a misleading "Never". The
  line states what happened and does nothing; **Sync** in the menu is the way to the page where your last ten runs are
  listed and where a resume is offered. The end-of-run toast and the sync status line make the same distinction: a run
  stopped by a crash or Steam reload reads "Sync interrupted — … so far." rather than blaming a Cancel you never
  pressed, and the status line compares progress against the run's planned total (e.g. "3 of 10 games processed").
- **The next sync continues where the last one stopped.** When a run was cancelled, interrupted, or paused and left work
  the next run can skip, syncing again completes the library: the platforms that already synced in full are skipped, and
  even in the platform that stopped, only the games it hadn't finished are processed — the ones already correct are
  skipped, so a resume finishes quickly and the counter shows just the remaining work. This is true whether or not you
  restart Steam in between.
  - **The line under the Sync page's button is what tells you a resume is waiting** — for example "1200 games already
    synced — a resume continues from there." It counts what is already done, not what is left: Tender can only know the
    finished side without asking your server, so no total is shown. It is left out in the one case where Tender knows a
    resume is possible but cannot put a number on it — a library synced before Tender started recording per-game
    progress, where whole platforms are skipped but no individual game is counted.
  - **The button says what the press does, not what the library needs.** With **Skip preview** off it reads **Check for
    changes** whether or not a resume is waiting, because that press works out a preview and adds nothing to Steam
    either way — the line under it is where the resume shows. With **Skip preview** on the press starts the run, so the
    button names it: **Resume Sync** while there is work to continue, **Sync Library** once a run has finished in full.
  - **A run that stopped early still counts.** Even a run cancelled inside its very first platform had already added
    games and would skip them next time, so that is a resume too. There is nothing to continue — no line, and no
    **Resume Sync** — whenever there is nothing for the next run to skip: a first run stopped before a single game was
    added, a **Force Full Sync** since (see below), or removing your shortcuts in the meantime. A run that ended in an
    **error** offers no resume either: those usually fail before adding anything, so "resume" would be the wrong word
    for it.
- **Force Full Sync starts over from scratch.** On the **Sync page**, under Options and behind a confirmation, **Force
  Full Sync** clears Tender's record of what it has already synced and re-fetches every platform and collection from
  RomM on the next run — and that run also rewrites every shortcut instead of skipping the ones that look correct, so it
  repairs anything that drifted on the Steam side (a manually edited or broken shortcut). Reach for it if you suspect a
  platform is out of sync or want a clean rebuild; a normal sync — or a resume — is enough for everyday updates. It is
  greyed out until you have run at least one sync, and while a sync is running.
  - **Your "Last sync" line is left alone.** Force Full Sync only re-arms the next run — it does **not** wipe your sync
    history, so the **Last sync** line keeps showing when your library last synced (or the last attempt) instead of
    dropping back to "Never". The next preview names the full re-sync explicitly: above the change line it reads **"Full
    re-sync — all platforms re-fetched."**, so a big "Games: … updated" count reads as the intended rebuild rather than
    a surprise. The button stays put after you press it — pressing it again simply re-arms the same fresh start.
  - **Nothing is left to resume afterwards.** Force Full Sync discards exactly the records a resume would continue from
    — both what it knows about finished platforms and what it knows about each already-correct game — so the line naming
    what would be skipped goes, and with **Skip preview** on the button reads **Sync Library** again even when your last
    run was cancelled or interrupted. Your games stay in Steam; it is only Tender's record of what is already correct
    that goes, which is what makes the next run redo all of it. Whichever button you press next, the run is a full one —
    nothing on the page promises otherwise.

## Multiple versions of a game

When your RomM library holds several dumps of the same game — region variants like `(USA)` / `(Europe)` / `(Japan)`,
multi-language dumps, or revisions — Tender treats them as **one game** and creates **one Steam shortcut** for it, not
one per dump. RomM already groups these versions together; Tender mirrors that grouping. Because of this, the sync
counts (in the preview and the completion toast) count **games**, not individual files: a five-region game is one
"added", not five.

The version the shortcut points at (the **active version**) is chosen automatically: a version you have already
installed wins, otherwise the shortcut follows the default version you chose in RomM, otherwise Tender picks the best
dump for you (see below). You can change it yourself from the game's page — see
[Managing Games → Versions](managing-games.md#versions). When a game's platform isn't synced and its versions sit in
different collections, Tender reads every collection before it creates the shortcut and picks among all of those
versions, so the version does not depend on which collection happens to be synced first. A shortcut that already exists
keeps its version: pick another on the game's page if it isn't the one you want.

**How Tender picks the best dump, and how the shortcut is named.** When nothing is installed and you haven't set a
default in RomM, Tender ranks the dumps like a 1G1R (one-game-one-ROM) tool. A **finished release always beats a
prerelease** — a beta, prototype, alpha, sample or demo dump loses even to a finished release from a less-preferred
region (so a finished Japanese dump wins over a US beta). Among finished dumps, it prefers a region in the fixed order
**World → USA → Europe → Japan**, then any other region alphabetically, and a dump with no region last. (This is a fixed
order, not language or system detection.) Within one region it then prefers the **newest revision** (a `(Rev 1)` dump
over the plain release, a `(Rev 3)` over a `(Rev 1)`), and finally prefers the plain base game over a filename-only
re-dump like `(Virtual Console)` or `(Extended Edition)`. You can change the preferred region — see
[Preferred region](configuration.md#preferred-region) in Configuration. The **name** of the Steam shortcut follows the
same ranking (ignoring what's installed or set as default), so a multi-region game gets a readable name rather than
whichever dump happens to sort first: a game with two Japanese dumps and one US dump is named after the US dump, while a
game that only exists as a Japanese dump honestly gets its Japanese name. The name is chosen **once, when the shortcut
is created, and never changes automatically** afterwards — even if you later switch to a different version, change the
RomM default, or change the preferred region. This keeps the shortcut's artwork, collections and playtime intact. It
does mean the shortcut's name can differ from the version it currently launches, and that changing the preferred region
only affects games synced **after** the change.

If one game has **several Steam shortcuts** — from a library synced before Tender made one shortcut per game, or because
RomM joined two games that each had one — the next sync of its platform that runs to its end keeps **one** and removes
the others. The preview counts them under removals. A game a collection brings in, with its platform turned off, goes
the same way, whichever of its versions the collection holds: the sync reads the versions RomM lists for the game. A
version no collection holds that RomM no longer lists for the game — deleted, hidden from your user by an admin, or
moved to another game — keeps its shortcut, and the collection is then read again on every sync rather than skipped. If
RomM instead moves the version the collection holds to another game, the version left behind is a game no collection
holds: with its platform turned off, its shortcut is removed as any game's there is, and the collection is skipped again
from the next sync. A version RomM joined to the game after Tender last read it, and that no collection holds, is not
treated as part of the game: with its platform turned off, its shortcut is removed as any game's there is. The game then
keeps one shortcut, the one of the version the collection holds, and the removed shortcut's Steam collections,
Favorites, hidden state and artwork set in Steam are not moved over to it. An installed version stays installed, and the
version picker still offers it. A game on a platform RomM no longer lists keeps its shortcuts for good, since no sync
reads that platform. A game one of whose shortcuts is running when the sync reaches its platform or its collections, or
when the sync removes shortcuts at its end, keeps them only for now: the next sync after it has quit converges it. The
shortcut that stays is the one of the version you have installed, the ranking above choosing among several; with none
installed, the one of the version Tender would pick among them, as above, a version RomM has a file for before one
without. A version RomM no longer lists keeps its shortcut only when it is installed and no version RomM lists is, or
when no version RomM lists has a shortcut — then the installed one, else the one added to RomM first. Before a shortcut
goes, the one that stays is added to the Steam collections the removed one was in, Favorites included, is hidden if the
removed one was, and takes over every image but the icon you set in Steam for the removed one where it has none set in
Steam itself; that Favorites and Hidden carry over has not been checked on a device. The removed shortcut's icon set in
Steam, its own Steam playtime and screenshots, and a controller layout saved under its name do not move. Tender keeps
each version's saves, playtime and download, so switching to another version later finds them where they were.

## Per-Platform Toggles

Not every platform in your RomM library needs to be synced to Steam. The **Platforms** tab of the **Library** page is
where you enable or disable them.

1. From the main page, tap **Library**; the **Platforms** tab opens first (L1/R1 switch tabs)
2. The list holds every platform your server reports with at least one ROM, or whose count it does not give, in two
   groups: **Synced** above **Available**
3. Each row carries a coloured dot, the platform's name and its sync toggle. The dot is the platform's BIOS state at a
   glance; the **BIOS files** section of the pane on the right says it in words for the row you are on, and
   [Library › Platforms](bios-management.md#library-platforms) explains the colours. Press A on the row to toggle it
4. **Enable all** / **Disable all** sit above the groups
5. Only enabled platforms are included in the next sync

The groups are worked out when you open the page and stay put while it is open, so a platform you switch off does not
jump out from under you mid-list. The next time you open the page it will be in its new group.

Picking a platform shows everything else about it on the right: how many of its ROMs are on RomM and how many are in
Steam, the emulator core it launches with, its BIOS files, and the two ways to take it back out of Steam. See
[BIOS and Emulator Core Management](bios-management.md#library-platforms).

On a fresh setup every platform starts switched off, as collections do: switch on the platforms you want, or use
**Enable all**, before your first sync. Turning one platform off affects only that platform — every other platform stays
as it is. The turned-off platform's games leave Steam at the next sync, apart from any an enabled collection still
holds, and turning it back on brings them all back with the sync after that.

A toggle belongs to the platform's folder in RomM, so two platforms of one console in folders of their own — a
`snes-hacks` folder beside `snes`, say — are switched separately. Updating Tender switches no platform on or off: an
installation whose toggles were never touched, where every platform was synced, keeps every platform switched on.

If Tender ever cannot take its settings file over — the file is damaged, or was written by a version too old to read —
it starts again from its defaults; your platforms are then switched on again the next time Tender reads RomM's platform
list, so the next sync keeps the games already in Steam. Switch off the ones you had off before.

A toggle that cannot be saved goes back to what it was, and a line under **Enable all** / **Disable all** says so.

<!-- Screenshot: Library › Platforms with the list on the left and one platform's detail on the right -->

## Collections

Tender automatically creates Steam collections for each synced platform, named by the platform's name in RomM — a custom
name you gave the platform in RomM does not change it. Collection names include your machine's hostname to avoid
conflicts if you run Tender on multiple devices:

- `RomM: Nintendo 64 (steamdeck)`
- `RomM: Game Boy Advance (steamdeck)`
- `RomM: PlayStation (htpc)`

Collections appear in Steam's library sidebar and can be used to browse games by platform.

### Syncing RomM collections

The **Collections** tab of the Library page lists the **kinds** of collection on the left, and the selected kind's
collections as a table on the right. From the top, the list holds:

- **Collections** — the collections you (or, on a shared server, other users) picked by hand in RomM.
- **Smart collections** — saved searches, whose games are whatever the search matches when the sync runs.
- Under **Autogenerated**: **Franchises** and **IGDB collections** — groupings RomM builds from IGDB metadata. They have
  no owner.
- Under a thin line, **Favorites** — your own RomM favorites collection. Its row carries its sync switch and the number
  of games in it.
- Last, **Other users' collections** — a row with its switch in it, saying how many of the listed collections are other
  users' (for example `3`); its pane says whether they are shown. Selecting it shows what the switch does (see below).

Each kind row other than Favorites says how many of its collections are on, for example `4 of 12`. The page opens on
**Collections**.

**Turning a collection on adds all of its games to Steam at the next sync — including games on platforms you have not
synced.** A collection is not limited to the platforms you switched on under Platforms: every game in it is added, and
the games are grouped in a Steam collection named after it, `RomM: [<name>] (<device>)`. Each kind's pane says this in
its first sentence. What **Distinguish collection types in Steam names** adds to the name is under
[Collections that share a name](#collections-that-share-a-name).

The table has these columns:

- **Collection** — the collection's name.
- **Owner** — _you_, or the RomM user name of the user it belongs to (Collections and Smart collections only). Until
  Tender knows your RomM account it cannot tell which are yours, so it shows each collection's owner name instead.
- **ROMs** — how many games RomM lists in it.
- **In Steam** — how many of those games are already in Steam. The difference to **ROMs** is roughly what turning the
  collection on adds (roughly, because several versions of one game share one shortcut). A dash means Tender could not
  tell, not that there are none.
- **Sync** — the switch.

Collections that are on are listed first. The order stays put while the page is open, so switching one does not move it
out from under you.

A **Search** box beside the buttons narrows the table with a **fuzzy** name match, so a loose or partial query still
finds a name. The table shows at most 50 rows; when more match, a line under the table says how many more there are —
type in the search to bring them into view. If a kind lists nothing with the search empty, and **Other users'
collections** is off and hiding some of it, a line says how many of other users' collections it is hiding.

**Enable all** and **Disable all** switch every collection the table lists — with a search typed, exactly the
collections the search leaves — including any past the first 50. When the table lists more than 20 — with a search, when
the search leaves more than 20 — they ask for confirmation first; 20 or fewer are switched straight away. After the
confirmation closes, whichever way you answered, you are back on the button you pressed. On **Franchises** or **IGDB
collections** they only ever switch that one type. While **Other users' collections** is off they never switch someone
else's. The collection the **Favorites** row switches is not in the Collections table, so they leave it alone — but when
that row is greyed because more than one favorites collection counts as yours, those are ordinary rows of the
Collections table and they switch them too.

If a collection's switch does not take — for example while a RetroDECK path migration is pending — it flips back and a
line says why: in the pane for a table switch or Enable all / Disable all, and under **Other users' collections** for
the Favorites switch. **Other users' collections** itself reports a failure to save in the same place. The line goes
away with the next change that works there.

If the collection list cannot be read, the pane shows what went wrong. Leave the tab and come back to try again.

If you have switched on any collection of a kind and RomM cannot list that kind, the sync stops with an error before it
changes anything in Steam, rather than reading the kind as empty and removing the games only its collections brought in.
A failed sync raises a toast saying why, and if you are on the Sync page, the reason also shows under its start button —
as it does when a preview cannot be worked out (see [Starting a Sync](#starting-a-sync)). A collection deleted in RomM
is different: it is missing from a list RomM did give, so the sync removes its Steam collection, and the games only it
brought in, as usual.

The **Show collection games in platform groups** setting — whether games pulled in via a collection also get added to
their platform's Steam collection, which carries the platform's name in RomM even when you don't sync that platform —
lives on the **Settings** page under **Steam Library**, alongside the preferred-region preference. It applies to every
sync, so it sits with the other set-and-forget preferences rather than on this tab.

#### Other users' collections

On a **shared RomM server** the collection list includes every other user's _public_ collections alongside your own. The
**Other users' collections** row at the foot of the list carries a switch that decides whether they count:

- **On** (default) — every collection the server lists, including other users' public ones. Their **Owner** column shows
  their user name.
- **Off** — only the collections you own. Other users' collections are hidden from the tables and left out of the sync,
  even one you switched on earlier — turning the switch back on brings your earlier choices back, since it does not
  change which collections are switched on. The `N of M` counts follow it too.

**Franchises and IGDB collections always appear** either way: they are auto-generated groupings that have no owner. The
switch only takes effect once Tender knows your account, which it learns the first time you sign in (existing sign-ins
pick it up on the next connection check). Until then turning it off hides nothing.

Another user's public **favorites** collection is listed under **Collections** like any other of theirs, with their name
as its owner. If more than one favorites collection counts as yours — which can happen before Tender knows your account
— the **Favorites** row is greyed out with "more than one, listed under Collections", and each of them has its own
switch under **Collections**. If your account has no favorites collection, the row is greyed out with a dash.

#### Collections that share a name

If two enabled collections share the same name — for example a hand-picked collection and a smart or virtual collection
called the same thing, or (on a shared server) another account's public collection — what happens depends on the
**Distinguish collection types in Steam names** setting on the **Settings** page under **Steam Library**:

- **Off** (default) — the same-named collections **merge into a single Steam collection** carrying the combined set of
  games. RomM allows collections to share a name, but Steam identifies a collection by its name, so Tender unions their
  members rather than dropping one. Names that differ only in **capitalisation** ("7 up" vs "7 Up") count as the same
  name and merge too — Steam itself treats collection names case-insensitively.
- **On** — hand-picked collections (**Collections** and **Favorites**) keep their plain name, and every other kind gets
  its **type** added to the Steam name: `(Smart)`, `(Franchise)` or `(IGDB Collection)`. A hand-picked collection, a
  franchise and an IGDB collection all called "Mario" become `RomM: [Mario] (<device>)`,
  `RomM: [Mario (Franchise)] (<device>)` and `RomM: [Mario (IGDB Collection)] (<device>)` — three Steam collections.
  Collections that end up with the same Steam name still merge: two of the same name **and** type, and also a
  hand-picked collection named, say, "Mario (Smart)" with a smart collection called "Mario".

The setting applies on the **next normal sync** — no Force Full Sync is needed. After flipping it, run a sync: Tender
creates the Steam collections under their new names and, at the end of a sync that finishes in full, removes the
old-named ones.

If you had the setting on with an earlier version, your hand-picked collections were named with `(Standard)` in Steam,
such as `RomM: [Kids (Standard)] (<device>)`. They are now named without it, as `RomM: [Kids] (<device>)`: the first
sync that finishes in full creates the new ones and removes the `(Standard)` ones. A sync that stops early (cancelled,
paused or interrupted) can create new ones without removing the old ones, so you may see both for a while. They are new
Steam collections, holding the games the sync puts in them.

## Artwork

Each synced game gets up to five types of artwork:

| Type                  | Source                                                          | Where It Appears                |
| --------------------- | --------------------------------------------------------------- | ------------------------------- |
| Portrait Grid (cover) | RomM — SteamGridDB until RomM's arrives, or where you chose one | Library grid tiles, collections |
| Hero Banner           | SteamGridDB                                                     | Game detail page background     |
| Logo                  | SteamGridDB                                                     | Title overlay on hero banner    |
| Wide Grid             | SteamGridDB                                                     | Recent games shelf, list view   |
| Icon                  | SteamGridDB                                                     | Taskbar, small UI elements      |

Cover art is applied from RomM, unless you chose a cover from SteamGridDB in the game's
[ARTWORK tab](managing-games.md#the-artwork-tab). A game without a cover — usually one RomM has no cover for — gets
Tender's pick from SteamGridDB's covers, and once RomM has a cover for it, the next sync sets RomM's cover in its place
at once and its preview counts it among the cover updates; a cover you chose or set in Steam stays. The SteamGridDB
images and that cover require a [SteamGridDB API key](configuration.md#steamgriddb-api-key); games without a SteamGridDB
match show Steam's default placeholders for hero, logo and wide grid, and Tender's logo as their icon.

Icons, wide grids, logos and missing covers arrive in the background, without opening each game: after every sync and
when Tender starts, every game Tender manages gets the ones it has none of yet, a few games at a time. The icon, the
wide grid and such a cover come first, game by game, so a new game shows in the desktop client's library list, the
library grid and Big Picture's search with its images; the logos follow, since a logo shows only on the game's page. A
game the sync has just added shows an empty spot in the desktop client's library list until its icon arrives. Without a
SteamGridDB API key nothing is fetched, and a game the sync adds keeps Steam's default icon instead. When Steam's memory
is nearly full the background job stops, and goes on after Steam restarts or after the next sync.

The background job leaves an image you set yourself alone. When SteamGridDB has no icon for a game, the game shows
Tender's logo as its icon, and the job and opening the game's page ask again after a week, or at once when a sync brings
the game a new SteamGridDB match from RomM; an icon Steam did not accept is asked for again after a week too. If the job
stops before a game gets Tender's logo, the job's next run gives it, without asking SteamGridDB again. **Refresh
Artwork** asks at once. Opening the game's page asks by the same rules as the background job, so it too leaves an icon
you set yourself alone. A game that had no icon at all before shows its first one after Steam restarts, which switching
between Game Mode and Desktop Mode does.

The hero banner is set the first time a game's page is opened in a session, and so are an icon, a logo, a wide grid and
a cover the background job has not set yet; each only where the game has none (Tender's logo counts as no icon): an
image you set yourself, in Steam's own artwork options or with another tool, stays, until you switch the game to another
version, which replaces the hero banner, icon, logo and wide grid with that version's and sets that version's own cover
— an image you chose for that version comes back with it. When SteamGridDB has no icon, logo, wide grid or cover for a
game, or Steam does not accept an icon, logo or wide grid, neither the background job nor opening the page asks again
for a week, or until the game's SteamGridDB match changes; a cover Steam did not accept is asked for again at once.

Opening a game's page also keeps the images Tender picked from SteamGridDB current, at most once a week per game, and
says which ones it replaced ([Refreshing Artwork and Metadata](managing-games.md#refreshing-artwork-and-metadata)).

You can refresh artwork for any individual game from its game detail page; that reloads RomM's cover and downloads
Tender's pick anew for every image on automatic, while an image you chose and one set in Steam stay
([Refresh Artwork](managing-games.md#refresh-artwork)).

## Re-Syncing

Running sync again updates your library with any changes from RomM (new ROMs, renamed games, new artwork, and so on),
and with the platforms and collections you turned on or off. Existing shortcuts are updated rather than duplicated.

When the version a shortcut is bound to is no longer available on RomM — deleted there, or hidden from your RomM user by
an admin, which RomM answers the same way — the shortcut **stays bound to it**, installed or not, with its name, launch
options, artwork and playtime, and in its platform's Steam collection. The exception is a game that also has another
shortcut: then the two converge to one, as described under [Multiple versions of a game](#multiple-versions-of-a-game).
A Steam collection made from a RomM collection drops such a version, since RomM no longer lists it there. That holds
when the game still has other versions on RomM and when every version of it is gone. A version you hid yourself is not
gone: see [Hiding a game in RomM](#hiding-a-game-in-romm). The game's page says the version is no longer available and
what that means for a downloaded copy; to play another version, choose it in the
[version picker](managing-games.md#the-switch-version-control), and to remove the game, use
[Clean Up Removed RomM Games](managing-games.md#cleaning-up-versions-removed-from-romm).

On a platform you sync, the game's other versions stay with that shortcut, also when the version that is gone was the
one that carried the game's match in RomM: the sync gives them no second shortcut. Tender cannot tell that case from a
version RomM separates from the game while the version it was matched through is hidden, so such a version stays with
the game, without a shortcut of its own, until the hidden one is listed again. A hidden version RomM matched to another
game likewise stays with this one while it is hidden, and moves to its own game once it is listed again.

A platform RomM no longer lists at all is gone from RomM rather than turned off, even while it is still on in Tender:
its games keep their shortcuts and their place in its Steam collection, each game's page says the game is no longer
available, and only the cleanup removes them; after such a sync they appear under **Data Management › Gone from RomM**.
A game on it that came in through a collection is asked about by its id, as described below.

One case still moves the shortcut: the same file coming back under a new id, as after a server switch or a re-import.
Where RomM serves a version of the same game with exactly the old file name, the shortcut follows it and keeps its
appId, artwork, collections and playtime. The new version is not downloaded yet: its page offers a download. Where the
old version's copy lies in RetroDECK's folder, that download fetches the new one into Tender's library and removes the
old copy, as a download of another version always does; where the old copy lies in Tender's library, at the very place
the new one would land, pressing first opens the dialog that asks before replacing it.

What a sync still removes is a game outside what you sync: its platform is turned off and no enabled collection holds
it. A collection that holds any version of a game holds the game, so a game you switched to a version the collection
does not list keeps its shortcut while the collection still holds another of its versions. A game a collection brought
in, that no collection returns any more, is asked for by its id: if RomM still has it, it left the collection and its
shortcut is removed; if RomM answers that it is gone, or does not answer, the shortcut stays, and the next sync asks
again. A game RomM answered as gone then appears under **Data Management › Gone from RomM**, until a sync or the cleanup
finds it on RomM again. Tender remembers whether a game last came in through its platform or through a collection; a
game it has no such record for yet, as after the update that added it, is judged by the collections' last completed sync
instead. A version gone from RomM stays bound, and does not keep its platform from skipping: the next sync reads the
platform in full and records what RomM has now, as [Time estimate and progress](#time-estimate-and-progress) describes,
and later syncs skip the platform again while nothing on it changes. A game that also has another shortcut is the
exception: its shortcuts converge as [Multiple versions of a game](#multiple-versions-of-a-game) describes, and its
platform is read in full until they have.

Sync itself never purges a retained local ROM row, installed content, saves, or playtime solely because RomM stopped
returning that id. Removing that state requires the separate confirmed
[Clean Up Removed RomM Games](managing-games.md#cleaning-up-versions-removed-from-romm) workflow.

### Hiding a game in RomM

RomM has two kinds of hidden, and Tender treats them differently:

- **Hidden by you** — the game's own **Hidden** status in RomM. Tender takes it as a request to take the game out of
  Steam. A game whose every version you hid loses its shortcut on the next sync that runs to its end, whether a platform
  you sync or a RomM collection brings it in. The preview counts it under removals. Its downloaded files, its saves, its
  download record and Tender's playtime stay, as for a platform you turn off. Unhide it in RomM and a later sync brings
  the shortcut back as a new one: what was set only in Steam — the Steam collections you put it in yourself, Favorites,
  artwork set in Steam, its own Steam playtime — is not restored. A hidden version of a game that still has a visible
  version keeps the game's one shortcut, and the version picker labels it _"Hidden in RomM"_. A Steam collection made
  from a RomM collection counts a version you hid as not in it, as RomM's own collection view does: where a collection
  holds only a hidden version of a game that keeps a visible version elsewhere, the game leaves that Steam collection
  and keeps its shortcut. A game that is running when the sync removes its shortcut keeps running.
- **Hidden from you by an admin** — under _Hidden games_ or _Hidden platforms_ in RomM's settings. RomM answers such a
  game as if it were deleted and lists it nowhere, so Tender cannot tell the two apart: it is no longer available on
  RomM, as above: its shortcut stays, and
  [Clean Up Removed RomM Games](managing-games.md#cleaning-up-versions-removed-from-romm) removes it from this device.
  For an admin, such a hide has no effect.

Each sync asks RomM once which games you hid. When that answer cannot be read, nothing counts as hidden, and no shortcut
is removed on its account.

## Removing Shortcuts

To remove one platform's games, use that platform's pane in **Library › Platforms** — see
[Removing a platform from Steam](managing-games.md#removing-a-platform-from-steam). For the library-wide removals, use
the **Data Management** page; see [Troubleshooting — Data Management](troubleshooting.md#data-management) for the
populations it lists and what each one offers.

If you delete a synced game directly from **Steam's own library**, the next sync brings it back. Tender notices the
shortcut is gone at sync start and re-creates it, so deleting through Steam is not a permanent way to remove a RomM game
— use one of those two places for that.

---

**Previous:** [Configuration](configuration.md) | **Next:** [Managing Games](managing-games.md)
