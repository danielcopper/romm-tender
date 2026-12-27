# GLOSSARY.md — Tender domain glossary

This file is a glossary. It defines the canonical meaning of project-specific terms so that conversations, issues, PRs,
and code stay aligned. It is _not_ a spec or design doc — implementation docs live in `docs/architecture/`, and
architectural decisions live in `docs/adr/`.

When a term resolves during a discussion, it gets added here. When a term's meaning changes, the entry gets rewritten —
not appended to.

## Terms

### Aggregate

A cluster of domain objects treated as a single unit for data consistency. Per Cosmic Python chapters 1–7:

- Has **one root** entity (a dataclass) that is the only external entry point.
- Enforces all of its own **invariants** — outside code cannot violate them.
- Is the **transaction boundary**: saved atomically as a unit.
- Has exactly one **identity**. Other aggregates reference it by ID only, never by holding a Python reference to its
  internals.
- Mutation is **only via methods on the root**, named after the domain event that occurred (`adopt_baseline(...)`,
  `confirm_slot(...)`, `mark_installed(...)`). Direct field assignment from outside the aggregate's own methods is
  forbidden.
- Has exactly **one Repository** Protocol. The Repository's job is "give me this aggregate by ID, save this aggregate" —
  it may touch multiple tables under the hood.

What an aggregate is _not_: a DTO sent to the frontend, a query projection, or "stuff that happens to live in the same
file." Aggregate boundaries are **invariant boundaries**, not storage boundaries.

Chapters 8+ of the CP book (domain events + message bus) are explicitly out of scope. Triggers for revisiting that scope
are documented in `.claude/rules/adapters-domain.md`. The concrete aggregate set, its tables, and the enforcement layers
live in `docs/architecture/database-design.md` — this entry defines the term, not the inventory.

### Value Object

An immutable member of an aggregate, built whole and never mutated in place — a `@dataclass(frozen=True, slots=True)`,
not a `@cosmic_aggregate` root. It has no identity of its own and no mutation surface to police, so it carries neither
the decorator nor the verb-method discipline an aggregate root does. `FileSyncState` (inside `RomSaveSyncState`) is the
canonical example. The foil to **Aggregate**: a root has identity and methods; a value object has neither.

### Repository

The single persistence seam for one **Aggregate** — "give me this aggregate by id, save this aggregate." Exactly one
Repository per aggregate root (Protocol in `services/protocols/`, SQLite adapter behind it). It may touch several tables
to reconstruct or persist the aggregate — the `RomSaveSyncState` repository spans `rom_save_sync_states` +
`rom_save_files` — but callers see only `get(id)` / `save(id, aggregate)`. It _is_ the load/save layer; the service
layer never wraps it in a second one (no `StateService`-style holder between service and repository). Reached only
through the **Unit of Work** (`uow.rom_save_sync_states`, `uow.rom_installs`, …), never constructed directly.

### Unit of Work

The atomic transaction boundary one operation works inside, and the carrier of the **Repositories** for that
transaction. Owned by the service layer at the operation's entry (never by `main.py` endpoints); a `with uow:` block
opens one connection, exposes the repositories, and commits on clean exit / rolls back on exception (stdlib `sqlite3` +
`run_in_executor`, per [ADR-0004](docs/adr/0004-sync-sqlite-unit-of-work.md)). Kept **narrow** — it wraps only the
database reads/writes, never network/file I/O or a frontend round-trip; cross-operation consistency comes from the
operation's own serialization (the per-ROM save lock, the single library-sync task), not from holding a UoW open.

### What Tender is

A **RomM client** called Tender. It syncs a RomM library into Steam, shows itself inside Steam's own interface — a Quick
Access entry, a section on the game page, the panel — and talks to a RomM server as a registered client. It hosts
itself: its backend runs as a process of its own, and it runs beside a Decky Loader when one is installed. It is not a
plugin, neither Decky Loader's nor Steam's.

_Avoid_: **the plugin** or **this plugin** for Tender, and **Steam plugin**, **Decky plugin**, **plugin loader**,
**plugin folder**. Each says that something hosts or loads Tender, and nothing does. Say **Tender**, or name the part
that is meant: **the backend** (the process) or **the panel** (the code that runs in Steam). "Plugin" stays for what
really is one, such as Decky Loader's plugins or a build tool's.

### Display name (Tender) vs identifier (romm-tender)

The program has two names, and they are not interchangeable. The **display name** is `Tender`: the one a person reads —
a toast's sender, the label on the Client API Token in their RomM account, the client a registered device is listed
under, the headline of a README they open by hand. The **identifier** is `romm-tender`: the one a machine spends —
folder names, the outgoing `User-Agent`, the `localStorage` breadcrumb key. A new string picks by its reader, never by
which one looks better in place. Folder names take the identifier where the folder is hidden — Tender's directories
under `~/.config`, `~/.local` and the rest; the one folder a user is meant to open, **Tender's folder**, is spelt like
the display name (`Tender/`) but is a literal of its own, `FOLDER_NAME` (`domain/tender_folder.py`), never read from
`DISPLAY_NAME` — a renamed program must not move every user's files.

Both live in `backend/domain/identity.py`, beside `VERSION` — which is the release this is, not a name at all. Three
constants in one module is not a fold: they are three different values, so no edit to one reproduces another by
accident. The identically SPELT pair is `PACKAGE_NAME` against `APP_DIR_NAME`, and that pair is exactly the one still
standing in two modules.

The display name has **two** homes, and nothing checks that they agree: `DISPLAY_NAME` in `backend/domain/identity.py`
and `DISPLAY_NAME` in `frontend/src/utils/toast.ts`. Inside a user-facing **sentence** it stays literal text —
interpolating a constant into prose costs readability and buys nothing. A **heading** is not a sentence: a headline and
the rule under it are one thing, so the headline is interpolated and the underline derived from its length.

The identifier has **four** homes, separate because they answer four questions that must stay free to disagree:

- `APP_DIR_NAME` (`domain/user_data_location.py`) — the name every directory the program derives for itself carries.
- `PACKAGE_NAME` (`domain/identity.py`) — the `User-Agent`, through bootstrap, and nothing else.
- `SESSION_BREADCRUMB_KEY` (`frontend/src/utils/sessionManager.ts`) — the `localStorage` key naming the open-session
  breadcrumb, so a rename orphans every row written under the old one.
- `DB_FILENAME` (`bootstrap/adapters.py`) — the name of the database file in the data root, so a rename that no start-up
  step moves the file for leaves every user's library under a name nothing opens.

Two homes have gone rather than moved, and both for the same reason. The folder a release unpacked into was Decky's
question, asked because Decky derived its four per-plugin directories from it
([ADR-0035](docs/adr/0035-the-release-builds-no-decky-artifact.md)). The folder EARLIER releases unpacked into was the
other half of the same story — what a start-up migration searched, which is a search nothing performs any more
([ADR-0036](docs/adr/0036-the-backend-hosts-itself.md)). Hosting the backend ourselves derives nothing: the directories
come from the environment, so neither question has an asker left. Why the four stay apart is argued once, in
`backend/domain/identity.py`'s module docstring.

_Avoid_: reading "a machine parses it" as "so it is the identifier" — the display name is machine-read too, by the
frontend that puts it in the QAM header.

### The program's directories

The seven directories this program reads and writes, resolved **once from the environment** by the entry point and
handed to `bootstrap()`, which derives none of them (`domain/app_directories.py`). The ladder is `TENDER_*` first — what
an installer resolved and wrote into the service unit — then the XDG variables, then built-in defaults; the back two
rungs are for a start by hand.

- **config root** — user-intent configuration: the settings file and its siblings.
- **data root** — what cannot be fetched again: the database with its two WAL sidecars, the single-instance lock beside
  it, a `save_sync_state.json` a release before 0.20 may have left, which nothing reads, and the installer's two copies
  of the database and settings — `update-backup/`, which every update replaces, and `rollback-backup/`, which a rollback
  by hand replaces, each of which can have a `.new` or `.prev` sibling beside it — and, on a machine updated from an
  install that kept covers there, a `covers/` or `artwork/` holding the files the move into the cache root did not take
  — and, where a start found the database under both names, the `romm_sync.db` it left as it was. This list is the one
  complete inventory of that root; the user guide names only what a user meets there.
- **cache root** — what can: the cover and artwork caches.
- **state root** — the log file.
- **runtime root** — the port file, in a directory the session clears at logout.
- **code root** — where the program itself sits; the launcher it ships is copied out of here.
- **bin root** — where a user's own executables go; the launcher is installed here, and every shortcut's `exe` names it.

The data/cache split is the load-bearing one: a system that clears caches must be able to clear one and not the other.
All but the code root and the bin root are named after `APP_DIR_NAME` — the code root is wherever the program was
installed, and the bin root is shared with every other program the user installed for themselves, so neither carries a
name of ours. The bin root has no XDG variable either: the basedir spec names the path, so its ladder is
`TENDER_BIN_DIR` and then the built-in default. Every reader takes the seven off the one `AppDirectories` the entry
point resolved, which reaches `bootstrap()` as an argument and the services as `WiringConfig.directories`; apart from
Tender's folder, nothing composes a directory of its own from a home or a folder name.

One folder named after the program is written outside the seven: [Tender's folder](#tenders-folder), `~/Tender` unless
the user chose another place. It is not a root resolved from the environment, and it sits where it does because it is
the one folder a user is meant to open in a file manager — a folder under `~/.local` is hidden there by default.

_Avoid_: **Decky-assigned directory** — those were named after the folder Decky Loader installed Tender into, which is
what made the data move on a rename, and nothing derives a directory from a folder name any more. Also avoid: plugin
directory, install directory. "XDG directory" is now only half wrong — the XDG variables ARE read, as the ladder's
second rung, but they are not where the answer comes from on an installed system.

### Standalone bundle / coexistence bundle / React bootstrap

The three files `pnpm -C frontend build` produces, and the names to use for them.

- **Standalone bundle** — `dist/index.js`. The panel with `@decky/ui` bundled inside it. For a machine where Decky
  Loader is not running, which is the normal case.
- **Coexistence bundle** — `dist/index-coexistence.js`. The same panel, taking `@decky/ui` from the copy Decky Loader
  has already loaded, through the `DFL` global. For a machine where Decky is running: a second copy never goes in beside
  one.
- **React bootstrap** — `dist/globals.js`. Installs `SP_REACT`, `SP_REACTDOM` and `SP_JSX`, which Steam does not define,
  and leaves Steam's modules and their **module scopes** for the panel. Its own file because `@decky/ui`'s component
  half reads React internals and searches while its modules evaluate, so it cannot be in the import graph of the module
  that creates the globals.

The two panel bundles differ in exactly one thing and are told apart by NAME — nothing inside either is read to choose
between them. Which one is loaded is the **injection**'s decision, taken from the machine rather than from the window.
Each does carry a build-time stamp of which of the two it IS. `frontend/src/boot/takeSteamModules.ts` decides with it
whether a hand-over without Steam's modules is a failed load, and `frontend/src/boot/searchingCopy.ts` names with it the
copy of `@decky/ui` that ran a search that missed. That answer is printed twice: on the start-up check's fallback page
and in the log line beside it.

_Avoid_: **DFL build** / **bundled build** — both name the mechanism rather than the situation, and the situation is
what the choice turns on. Avoid **the bundle** unqualified once more than one exists. Avoid calling the React bootstrap
a "shim" or a "polyfill": it installs Steam's own React, not a stand-in for it.

### Module scope

The variables one of Steam's ES modules declares or imports, exported or not. Most of Steam's components are only there,
so most searches of the panel and of `@decky/ui` go through the scopes. A page cannot read one; a debugger can, so the
backend reads them for the page during the **injection**.

### Start-up check

The question `frontend/src/boot/steamModules.ts` asks before anything mounts: did every search into Steam's own
interface find something? Almost everything the panel renders is a search predicate over Steam's minified modules, and
one Steam has moved past returns `undefined` with nothing thrown.

There are two checks. The first asks after the searches into Steam's modules, in the panel's factory, before anything
mounts. The second asks after the **Steam internals**, once Steam reports its services initialised, and never keeps the
panel from mounting. Both word a miss in one shape (`boot/startupMiss.ts`).

Each name checked states what its **absence costs**: the `panel` — the status quo of every name the first check asks
after, and never a Steam internal's —, a whole `feature` outside it, only its `appearance`, or — where the name is read
by a `diagnostic` and nothing else — a debug line naming a class instead of the class. On a miss that costs the panel,
the panel does not mount at all — the factory returns a **fallback page** instead and registers nothing. The page
distinguishes SOME searches missing from ALL of them (the React bootstrap never ran, or Steam's modules were read before
they were complete, neither of them `@decky/ui`'s doing), which is the first fact that leads to a repair.

A **miss the panel survives** costs less than the panel: it mounts as usual, the backend log carries the missing names,
and Main's notice ("Steam has changed", or "Steam was not read completely" where some of Steam's modules went unread)
names what does not work. Every miss writes that warning, the fallback page's included. The log line answers the same
question the page does — whose copy of `@decky/ui` ran the search — rather than naming a repair of its own, because the
costs below the panel do not all belong to the same program: `ControllerGlyph` is a search Tender runs itself, and
`playSectionClasses` is a `@decky/ui` export whose map is Decky's in the coexistence bundle. _Avoid_ **cosmetic miss**
for the pair: it is true of the glyph and false of `playSectionClasses`, whose absence nothing draws in the first place.

The second fact that leads to a repair is the **searching copy**: which installed copy of `@decky/ui` ran the predicate
that went stale, since the coexistence bundle runs Decky Loader's rather than ours. It is read ONCE per start and worded
by both surfaces, which is what stops the page and the log line from answering it differently. It gives SOME four
answers instead of one — Tender's own copy searched and missed (update Tender); Decky's copy searched and missed (update
Decky Loader, whose own interface and other plugins are affected the same way); Decky's copy does not export a name
Tender asks it for, which is two separately installed programs disagreeing about the package (bring both to current); or
what missed spans both kinds, which still settles Decky's copy — it carries every name asked of it and its searches for
them came back empty all the same — and leaves the rest to whichever kind of name that is. The **package disagreement**
is asked before the mixed answer because a name Decky's copy does not export is a fact about the two installs, where a
name it exports with an empty value is a search result whose cause is inferred.

Asked before them all: some of the names checked are not `@decky/ui` lookups at all — every entry marked
`deckyUiExport: false`: the three `SP_*` React globals, `NotificationStore`, a global Steam installs, and the searches
Tender runs with predicates of its own, `ControllerGlyph` among them — so a miss confined to those belongs to NO copy of
the package and names none. The **fallback page** then names no repair either, because a global can be among them and
who installed it on a machine running both programs is not this page's to decide. The log line is not in that position:
the globals whose absence costs the panel (the three `SP_*`) never reach it, and the names that do reach it in this
answer are searches Tender runs itself or `NotificationStore`, which Tender reads itself — so there the repair is named,
a newer Tender. (That is this answer's scope, not a universal: `playSectionClasses` reaches the log line too, and its
map is the package's.)

_Avoid_: **health check** — it asks one question at one moment and is not a recurring probe. Avoid **degraded mode**:
the panel is whole or it is absent, and a half-mounted panel acting on what it cannot see is the thing the check exists
to refuse. A miss the panel survives is not degraded mode: every page renders with every component it acts through, and
what is lost — a function outside the panel, a decoration the one place that draws it renders without, a name only a
debug line reads — is named on Main and in the log rather than left for a page to find.

### Steam internal

A name of Steam's client Tender depends on: a global or what it reaches through one (a `SteamClient` call, a store and
its members, an overview object's field), a route of Steam's router or `steam://` URL, the `SharedJSContext` target
title, the `steamloopback.host` origin. Valve promises none of them. Each is named in one list with two halves — the
panel's in `frontend/src/boot/steamInternals.ts`, the backend's in `backend/domain/steam_internals.py` — and each of the
panel's carries what its absence costs, on the **start-up check**'s scale but never the `panel`, since a second check
asks after them once Steam has started and the panel mounts whatever it finds missing.

Not a Steam internal in this sense: what a search into Steam's modules finds, whether `@decky/ui` runs it or Tender does
(the **start-up check**'s term), Steam's React tree and DOM, and Decky Loader's globals.

### Injection

Loading the panel into Steam's renderer from outside it: the backend attaches to Steam's CEF debugger and evaluates one
expression in the `SharedJSContext` target. There is no plugin loader in this path, nothing is copied anywhere, and no
manifest anybody reads.

The **marker** is the global that expression leaves behind (`window.__tender_panel__`), and it is the whole of how a
context says it already carries the panel. It is wiped by a **JS-context rebuild** — Steam building its renderer's
JavaScript world again, which is also what `Page.domContentEventFired` announces — and survives everything short of one.

_Avoid_: **deploy** and **install** for this, which name what #1902 will do with a service and a unit; injection is
about one Steam session and leaves nothing behind. Avoid **hot reload**: nothing here watches a file, and a rebuilt
bundle reaches Steam only when the context is rebuilt.

### Stranded panel

A panel whose marker names a backend process other than the one running. The marker names the process that wrote it by
its **instance**, a random value each process makes at start-up. A stranded panel was loaded by an earlier backend and
holds that backend's token, so it can reach no running backend. The backend **replaces** a stranded panel by having
Steam rebuild its JS context. The panel learns that it is stranded from the code the backend closes its upgrade with,
which also says whether that replacement is coming.

### Backend restart / JS-context rebuild / panel load

Three events, never one word for them. A **backend restart** loses the backend's memory and runs the start-up repairs
again (`Application.run_startup_repairs`). The backend then has Steam rebuild its JS context once no app is running, to
replace the panel the earlier process loaded (→ Stranded panel) — never the reverse: a JS-context rebuild leaves the
backend running. A **JS-context rebuild** (→ Injection) loses everything the frontend held in memory; `localStorage`
outlives it, which is what lets reload-adoption keep the span played before the rebuild. A **panel load** is the panel's
factory running, once per JS context.

_Avoid_: **plugin reload**, **plugin load**, **plugin start** — each names a host that loads Tender, and none says which
of the three events is meant.

### Load-failure card

The small card the injected expression draws into Steam's own document when there is no panel to open: the bundle did
not load, a Decky Loader too old to run beside kept it from being loaded, or the panel was loaded and neither its Quick
Access entry nor a toast could be had. It also comes where only one of the two Quick Access menus lacks the entry and no
toast can say so. It states Tender's version, Steam's build, the log path, where releases are listed — Decky Loader's
where that is what has to be updated — and the reason. Plain nodes and inline styles: it uses neither React nor
`@decky/ui`, because its own subject is that those may be exactly what is missing.

It carries **one action**. Where nothing was loaded that is to stop trying until Tender restarts, which reaches the
backend through a **debugger binding** and nothing else, and takes the card off the screen. Where the panel was loaded
it only closes the card. The restart meant there is the **backend's own process**, the same way back the crash state
has. Checking for an update is an address printed as text rather than an action.

**It is not the start-up check's fallback page** and the two are never called by the same name. The fallback page is a
React component rendered INSIDE a panel that did mount, when a search into Steam's interface came back empty. The issue
that asked for the card called it a fallback page, which is the wording this entry replaces.

### Crash record

The file the injection opens before it evaluates anything and closes once Steam's interface is still there some seconds
later (`<state_dir>/injection-guard.json`). A record found still **open** at the next attempt is a crash that already
happened; two in a row stop the injection, and a change in the **fingerprint** — Tender's version, a digest of the
bundle bytes, Steam's client build — drops the count so it starts trying again by itself.

An attempt the record says nothing about is **not counted**: the debugger stopped answering, the backend is shutting
down, nothing but the renderer was open, the load's own answer was lost, or a second injection began before the check
that answers for the first could run — in each of those there was no collapse to observe.

_Avoid_: **crash counter**, which is what this replaced — the crash leaves the marker standing, so within one Steam
session it can happen at most once and counting inside a session counts to one for ever.

### Endpoint (Tender) vs endpoint (server)

The word names two different things:

- **Tender endpoint** — a public method marked `@route` on **Endpoints**, which the panel reaches over the host's
  socket; nothing else is reachable that way. Its name is the name the panel declares it by, through its `endpoint()`
  function.
- **Server endpoint** — an HTTP route of a server Tender talks to: RomM's (`/api/roms`, …), in RomM's own sense of the
  word, and likewise SteamGridDB's.

_Avoid_: **callable** for a Tender endpoint or for the panel's declaration of one.

### Application / Endpoints

Two objects the backend is made of, built in this order:

- **Application** — the backend as `bootstrap/` builds it (`build_application()`): every wired service, plus what the
  process does with them as a whole — the start-up repairs and the shutdown. It runs none of them by itself; the entry
  point calls each at its moment.
- **Endpoints** — the class in `main.py` that holds every Tender endpoint, over the Application: each endpoint calls a
  use case on a service. Endpoints answers a refusal the use case raises in the wire's failure shape.

_Avoid_: **plugin** for either — Tender is not a plugin ([What Tender is](#what-tender-is)).

### Refusal / partial failure

- **Refusal** — an operation a use case will not carry out, for a reason the panel is told:
  `{success: False, reason, message}` on the wire. A use case raises it (`Refused`, `lib/errors.py`; from a domain rule
  `DomainRefused`, `domain/refusal.py`), and **Endpoints** (`main.py`) builds the answer. Not a **transport error**
  (`error.reason`, such as `backend_exception`), which is what a bug arrives as.
- **Partial failure** — an operation that stopped after doing part of its work: a returned result (`PartialFailure`,
  `lib/partial_failure.py`) that carries a reason, a message and what was done; never raised. Not a **partial-success**
  response, which is a full payload beside an additive failure flag (`server_query_failed`), and not a firmware
  **partial**.
- **Wire reason** — the `reason` either one carries; every one is held in the panel's `WireReason` union
  (`frontend/src/types/reasons.ts`). Not a transport error's reason, and not one the panel invents for itself.

### Persistence boundary (settings.json / SQLite)

Where a piece of persisted state lives is a deliberate decision driven by what the data _is_, not which file it
historically lived in. Per [ADR-0003](docs/adr/0003-json-sqlite-persistence-boundary.md), three buckets, and the bucket
picks the store:

1. **User-intent config** — flat, no relationships, the user sets it → **`settings.json`**. Includes credentials, scalar
   toggles, the sync-selection lists (`enabled_platforms`, `enabled_collections`), the save-sync feature toggles
   (`save_sync_enabled`, `sync_before_launch`, `sync_after_exit`, `default_slot`, `autocleanup_limit`), and
   `device_name`.
2. **Observed / derived-from-an-external-source** — read, not set → **read live by default**; persisted (in `kv_config`)
   only as a last-seen marker for cross-run change detection. The RetroDECK home path markers live here.
3. **Synced / derived relational state with real invariants** — per-ROM groups, history, caches of remote data →
   **SQLite aggregates**.

`device_id` now lives in the `kv_config` table; bucket-3 save state lives in SQLite aggregates. `save_sync_state.json`
is a dead store — nothing reads or writes it, and one an older release left in the data root stays there untouched.

### Cutover

The hard cut from JSON state files to SQLite ([#784](https://github.com/danielcopper/romm-tender/issues/784)) has
landed. "Hard" means **SQLite started empty** — the JSON state was not migrated into it, and the JSON-era domain classes
(`SaveSyncState`, `PluginState`) and `domain/save_state.py` were deleted in the same wave. Bucket-1 config
(`settings.json`) and the change-detection markers were unaffected; only the relational save/library/playtime state was
re-derived from scratch (re-synced from RomM, re-pruned against disk).

### kv_config

A key-value table for small singleton configuration values that don't justify their own aggregate or table. One row per
key.

Residents (per [ADR-0003](docs/adr/0003-json-sqlite-persistence-boundary.md)): the RetroDECK home path marker
(`retrodeck_home_path` + its pending-migration `_previous`), `device_id` (server-issued identity), `platform_names`
(`fs_slug` → name cache), `platform_ids` (each listed platform's record, keyed by its folder in RomM (`fs_slug`) — see
[core-emulator-selection.md](docs/architecture/core-emulator-selection.md#a-platforms-system)),
`save_directories_recorded`, the marker that the one-time pass recording the installed ROMs'
[answered save directories](#answered-save-directory) has finished over a detected emulator installation with no ROM
failing, `update_check_last_seen`, what the release checks last established (see _Available release_ below),
`update_available_toasted_version`, the release the user has been told about, `update_available_seen_version`, the
release the user has seen in Settings › Updates, `last_run_version`, the version the previous start ran as (see
_Rolled-back update_ below), and `update_failure_toasted_at` and `update_stopped_toasted_at`, the failed update and the
stopped attempt whose toasts were raised (see _Failed-update toast_ below). The schema version is **not** a `kv_config`
key — it lives in `PRAGMA user_version`.

A platform's name in `platform_names` is the `name` RomM's platform listing gives it, never its `custom_name` nor RomM's
`display_name`, with the `fs_slug` beside it where
[Steam Non-Steam Shortcuts](docs/architecture/steam-non-steam-shortcuts.md#collection-management) says.

**Not** a dumping ground: anything with its own lifecycle, invariants, or repeat-row potential gets its own aggregate.
`kv_config` is for the truly small, the truly singleton, and the truly miscellaneous.

### Custom header

An extra HTTP header the user configures for their own RomM front door, so a server behind an authenticating reverse
proxy (Pangolin, Cloudflare Access, Authelia, Authentik forward-auth) lets Tender's requests through. It is user-intent
config (`settings.json` `romm_custom_headers`, a list so the entry order survives), and its value is a **credential**:
write-only to the frontend, absent from every log line and refusal message.

Bound to the **destination**, not to a request's purpose: Tender attaches them to every request it issues to the
configured RomM origin, sign-in included, and to no other request it issues. Attachment is the claim — a redirect the
server answers with is followed by urllib, which carries them onward whatever the new host is (#1889). A custom header
never carries a name the transport sets itself — that would not add a header but replace one. _Avoid_: "auth header"
(that is the RomM bearer), "proxy settings", "header override".

### Rom (aggregate) vs ROM (file) vs RomM (server)

Three things spell similarly; distinct meanings:

- **Rom** — the aggregate / domain entity owned by Tender (`domain/rom.py`). Represents one ROM as Tender tracks it
  locally: identity, the denormalized `platform_slug`, sync metadata, the Steam shortcut binding.
- **ROM** (or "ROM file") — the actual playable game file on disk (e.g. `.iso`, `.cue`, `.gba`). What `RomInstall`
  records once a `Rom` has been downloaded.
- **RomM** — the upstream self-hosted server. The source of truth Tender syncs _from_.

Convention: always write `Rom` (PascalCase) when referring to the aggregate. Write "ROM file" when referring to the
on-disk artifact.

### Version (RomM: sibling) vs Region / Languages

A **version** is one concrete released dump of a game — its own RomM `rom_id`, its own file, its own save universe
(saves never carry across versions; matches RomM's per-ROM saves and RetroArch's per-content save naming). All versions
of one game form a **sibling group** (RomM's `sibling_roms`: same matched metadata id, per platform; unmatched ROMs are
solo groups). Key derivation: `domain/sibling_group.py`, persisted as `roms.sibling_group_key`
([ADR-0021](docs/adr/0021-sibling-group-one-shortcut-binding-active-version.md)).

- **Active version** — the sibling currently bound to the group's Steam shortcut (`roms.shortcut_app_id`); the one that
  installs, launches, and syncs saves. Binding = active version (ADR-0021).
- **Default version** — RomM's per-user `is_main_sibling`, which a user sets with the "Set as default version" toggle in
  the header of a game's page in RomM (the "Set default" button under the file info in RomM's older interface).
  Optional; respected read-only as a preselect, never written back.
- **Switch version** — the user-facing control (named after RomM's) that changes the active version within a group;
  rendered only when the group has more than one version (#1297/#1298).
- **Reachable** — a version in Steam through its group: any member of a group that holds a binding. The whole group
  counts because its one shortcut opens the game's page and **Switch version** moves across the group from there.
  Reachable is structural — membership of a group under a binding, not what the picker will switch to — and says nothing
  about the server: a version RomM no longer serves is still reachable while its group holds a binding, although the
  picker refuses a switch to one it knows is gone. Distinct from **bound**, which is the active version alone. A count
  of reachable ROMs is what a surface states about how much of a platform or of a collection arrived in Steam; a count
  of bindings is what it states about shortcuts (a platform states both, and they need not agree); a group with no
  binding raises neither (`reachable_count` vs. `count`, `services/library/views.py`). The platform count
  (`reachable_count`) is the reachable versions less those the fetch the platform's completion stamp records did not
  return and those carrying a gone-from-RomM mark (the exact rule, and why:
  [qam-panel.md § Library](docs/architecture/qam-panel.md#library)); the collection count (`in_steam_count`) is the
  reachable versions as the sync's collection filing resolves them, with no such exclusion. Both start from one
  computation, `domain/sibling_resolution.py`'s `reachable_rom_ids`.
- **Stranded version** — an installed version whose local saves the stranding verdict answers `unsynced`, or `unchecked`
  where the check could not tell, so leaving it strands them: the active version a switch would leave, or an inactive
  one already left. Unrelated to a **stranded panel**.
- **Convergence** — a sync taking a group that holds more than one bound shortcut down to one: the shortcut bound to the
  version `domain/sync_diff.py::converge_bound_groups` keeps stays, every other one is removed and its row **unbound**
  once the panel reports the shortcut gone, and every version's per-ROM state stays. A platform unit the sync fetched in
  full converges its groups, and the run's collection deliveries converge the groups they bring in, over the versions
  RomM lists as siblings of a delivered one; the preview counts the same removals, and a group one of whose shortcuts is
  running waits for a later sync. Not a **stale** removal: the version it takes the shortcut off is still a version of a
  game the sync syncs.

**Region** and **Languages** are **attributes of a single version**, parsed from its filename tags: `(Spain)` → where
that release shipped; `(En,Fr,De,Es)` → the languages contained in that one dump. A multi-language version is still one
version. UI rule: Region/Languages render on the game-detail page for the active version only — they are never a version
list and never the switch mechanism.

### file_path vs rom_dir (RomInstall paths)

The two path fields on `RomInstall` (`domain/rom_install.py`) answer different questions and must not be conflated:

- **`file_path`** — the **launch file**: the single file that is the ROM's launch identity. Present for every ROM;
  save-path resolution, ES-DE core resolution, and the displayed filename all derive from it. It is the **default** path
  a game's launch verdict is asked with — but the path asked with may differ without rewriting `file_path`: a multi-disc
  pin asks with the selected disc's path
  ([ADR-0014](docs/adr/0014-per-game-disc-selection-in-db-applied-as-bake-time-launch-path-override.md)). A game kept as
  a folder (PS3/RPCS3) is asked about its launch file too; what its emulator gets is said under
  [The start](docs/architecture/core-emulator-selection.md#the-start-one-command-handed-over-for-one-start)
  ([ADR-0019](docs/adr/0019-folder-as-launch-target.md)). `file_path` stays the launch **file** anchor in every case.
- **`rom_dir`** — the **dedicated per-ROM directory**, set for every game that lands in a folder of its own: a game RomM
  holds as a folder, whatever a download fetches of it, or a single `.zip` unpacked into a folder (**served shape**).
  **NULL only for a game RomM holds as one file, kept as it arrived**, which lives as a bare file directly in the shared
  `<roms>/<system>/` directory and owns no dedicated folder.

Folder-backed vs bare file is **read from `rom_dir` presence** — never re-derived from the file's parent directory,
never stored as a separate boolean ([ADR-0008](docs/adr/0008-rom-install-launch-file-and-rom-dir.md)). Migration moves
`rom_dir` whole when set, else the file; uninstall removes `rom_dir` whole when set, else the file. A future per-file
`RomFile[]` model — one row per physical file, each tagged with a RomM `category` (`game` / `dlc` / `update` / `mod` /
…) — is the planned shape for the multi-file features in
[#1125](https://github.com/danielcopper/romm-tender/issues/1125) /
[#2035](https://github.com/danielcopper/romm-tender/issues/2035) /
[#129](https://github.com/danielcopper/romm-tender/issues/129); it is an additive 1:N child of `rom_installs` (deferred
until those land), and `file_path` + `rom_dir` are its forward-compatible projection.

### Launchability

Whether an installed game's file starts with the entry Tender starts it through — the resolver's answer, asked with that
entry's label when the game's page, its emulator menu or a press on Steam's own Play reads it, and stored nowhere
([#2195](https://github.com/danielcopper/romm-tender/issues/2195) D2, D13, D26). It has four states, each with its own
sentence: it **starts**; it **has to be installed first** in an emulator (a PS3 `.pkg`, a 3DS `.cia`), named by the
system's entry for it where the system has one (D35); **this emulator does not start it**, with the resolver's reason
where it states one (an encrypted PS3 image without its key file) and the other emulators of the system established to
start it, where there are any; or whether it starts is **not established** — the resolver's reading of the file ended
without a take or a refusal, or no verdict could be given — which keeps Play on, names what could not be established
(RPCS3's own list of games not read, a disc image's key not checked, whether the entry reads its format at all) and
never says the game can start (D40, D41). The resolver judges a file by what the emulator starts, not by what the
frontend lists; a file the frontend would not list under its name gets a note saying so beside a start or a verdict not
established. Which of them refuse a start is `frontend/src/utils/gameLaunch.ts`'s. The resolver compares the file's
extension case-exactly, as ES-DE does, and Tender folds no case before it asks (D3).

### Start command / start hand-over

The **start command** is how a game starts with the entry in effect: the resolver's launch command for the game's own
path, as Tender runs it ([#2221](https://github.com/danielcopper/romm-tender/issues/2221) D1, D2). It is asked at every
start and stored nowhere (D7). An entry the resolver gives no **complete** command for is **not startable through Tender
yet**, with the resolver's reason. The **start hand-over** is that command, given to `tender-rom-launcher` for one start
only: a file in Tender's runtime directory the launcher claims, removes and runs (D15). A panel **holds starts** once it
watches Steam's starts and knows the appIds of Tender's shortcuts, and says so to the backend; while it does, no
hand-over means no start. While none does, the launcher makes a **start request**: it asks the backend for the command
itself, and the game starts with no save sync and no playtime
([#2936](https://github.com/danielcopper/romm-tender/issues/2936) D1, D3). _Avoid_: "bake" and "safely-bakeable" — they
named writing a command into a shortcut and Tender's own rule for which commands could be written; Tender does neither
(D7, D20).

### Missing download / forget a download

A **missing download** is a `rom_installs` row whose recorded file and folder are both absent; the row stays until the
user decides ([why](docs/architecture/database-design.md#a-download-whose-file-is-missing)). To **forget** it
(`Forget this download`) is the uninstall without the deletion: the row goes, no file is touched.

_Avoid_: **stale install** — the record is not stale, its file is missing. **prune** — nothing removes the row on its
own.

### No file on RomM

A ROM RomM still lists but holds **no file** for: RomM's `has_file_on_disk` is false, either because the file left its
disk (`missing_from_fs`) or because the game is physical. RomM answers a download of it with a 404. Tender stores the
flag on `roms.has_file_on_disk`, and the picker and the play button say _No file on RomM_
([how the sync treats it](docs/architecture/steam-non-steam-shortcuts.md#a-bound-rom-romm-holds-no-file-for)).

_Avoid_: **missing** on its own — a **missing download** is a local file gone from this device; **vanished** — a
vanished version is one RomM answers 404 for as an entity, while a ROM without a file is one RomM still knows.

### Adopt

To take something already present into Tender's records without having produced it. The object varies — a local save
file becomes a tracked baseline (`adopt_baseline(...)`), a play session survives a JS-context rebuild, an identity-only
claim picks up the debris of an interrupted removal
([ADR-0027](docs/adr/0027-claim-discipline-follows-the-recovery-bundle.md)), a ROM already on disk becomes an install —
but the rule does not: the recorded state derives from what was found, not from what Tender did. _Avoid_: claim
(reserved for the removal machinery's authorization), import, link, register.

### Adopted install

A `rom_installs` row for content Tender did not download. The row records its origin, **recognised**, as every install
made before Tender recorded one does; a download records **downloaded**. In every other respect an adopted install is
treated as a downloaded one, **including deletion authority** — uninstall and removed-game cleanup delete an adopted
ROM's files exactly as they would a downloaded ROM's. The rule under **Origin: downloaded / recognised** that a
recognised file outside the library changes only on the user's request is built in #2224. Until then the protection sits
at the moment of adoption — proving the content is the ROM the row will claim — never in a downstream exemption.

### Adoption candidate

An entry at the top level of the platform's ROM directory that no `rom_installs` row accounts for, whose shape matches
what the server serves, and whose **normalized name** equals the ROM's. "Candidate" carries the uncertainty
deliberately: a name says nothing about content, so until it is verified this is a guess — and what ranks one candidate
above another is only cheap evidence (a single-member archive's CRC32 from the ZIP index, an exact size), never proof.
The verification (CRC32/MD5, read from a ZIP's central directory where the content is archived) is always
user-triggered, never a wait imposed before Tender will say anything.

### Entry kind

What an entry on disk **is**, judged by its own type without following it: `file`, `dir` or `link`. There is no fourth
value — anything else a filesystem can hold (a FIFO, a socket, a device node) gets no kind at all, because "file or
directory" has no truthful answer for one and inventing one is what let a named pipe be offered as a game. One rule
answers this for every read of the filesystem, and the two kinds of read differ only in what they do with a kindless
entry: a **directory listing** leaves it out, while **describing one named path** reports it with the kind absent —
something that is there must never come back as nothing, or the next write goes over it in silence. A `link` is its own
kind rather than whatever it resolves to: an install row must be removable, the uninstall path refuses a symlink, so a
link is never adoptable however well its target resolves. _Avoid_: "shape" for this — **shape** is the
single-file-vs-folder question the server answers, and the two are different judgements about different things.

### Served shape

What a download of a ROM becomes on disk: a **file**, a **folder**, or both. It follows how RomM holds the game, not
what a download fetches of it: a game RomM holds as a folder is a folder, one with a single file in it included, and a
game RomM holds as one file is a file — except, for such a game only, a single `.zip` that may hold a disc image at its
top level (or, for a zip that holds nothing but one folder, at that folder's top level; macOS Finder's `__MACOSX/`
folder is ignored), which is both: the file it arrives as and the folder it is unpacked into once the zip's own
directory has been read. It is a file only when RomM lists its members (`archive_members`) and none at that top level is
a disc image. Decided by `served_shapes` (`domain/served_shape.py`); which sites ask it is
[backend-architecture.md](docs/architecture/backend-architecture.md#downloadservice-notes)'s.

### Unusable namesake

An entry whose **normalized name** equals the ROM's but which cannot become its install: the other **shape** — a
directory where RomM holds the game as one file, or a loose file where it holds the game as a folder (one with a single
file in it included) — or any `link`. A game RomM holds as one `.zip` that may be unpacked has both shapes (**served
shape**), so for it only a `link` is unusable. It is deliberately **not** an adoption candidate: nothing about it can be
taken over, so it is never offered, ranked or renamed. It is still reported, because the alternative is a download that
silently produces a second copy of the game beside it. The dialog's two exits are download-anyway (the server's copy
lands beside it, under the server's name) and cancel; neither touches the entry. The two reasons are not one reason: a
wrong shape is wrong only against what the server sends, so that refusal names the served shape, while a `link` is
unusable on its own terms and naming a shape beside it would suggest the other shape would have taken it. _Avoid_:
mismatched candidate, unusable candidate — the whole point is that it is not one.

### Library

Tender's own store of downloaded game files, at a place the user chooses. Nothing in it is moved except at the user's
request. It reaches a frontend only through **frontend links**
([ADR-0042](docs/adr/0042-tender-takes-emulator-answers-starts-emulators-and-keeps-its-own-store.md)). _Avoid_: ROM
folder (that is an emulator source's), collection (a RomM concept).

### Frontend link

An absolute symlink Tender places in an emulator source's ROM folder for a system, pointing at a game in the **library**
— at its file, or at its whole folder for a multi-file game. It is Tender's own exactly when it points at a library file
Tender records; only such a link is ever removed by Tender. One switch per frontend decides whether it gets links.

### Origin: downloaded / recognised

Where a game's file came from. **Downloaded**: Tender fetched it into its library, and Tender may move or delete it.
**Recognised**: the user placed it in an emulator source; Tender starts it where it lies and changes it only on the
user's request, and never deletes its saves.

### Normalized name

A ROM filename reduced to the game it denotes: extension removed, bracketed groups `(...)` / `[...]` dropped with their
contents, every run of non-alphanumerics collapsed to one space, lowercased, trimmed.
`Example Quest - Second Journey (Rev 1) (USA).zip` → `example quest second journey`. It is the candidate search's only
match key, applied identically to both sides. An empty normalization (a name that is nothing but tags) matches nothing
rather than everything. _Avoid_: fuzzy match, similar name — the comparison is exact equality of the normalized strings,
and no edit distance or token scoring is involved.

### platform_slug (denormalized)

RomM's slug for a platform's console (e.g. `gba`, `psx`), carried as a plain string on the rows that need it (`roms`,
`rom_installs`, `firmware_store`, `firmware_cache`). Two RomM platforms can share one — RomM's built-in `gc` and
`gamecube` are both `ngc` — so a slug does not name one platform; the **platform folder** does. There is **no local
`Platform` aggregate** — that was proposed in ADR-0001 and **dropped by
[ADR-0003](docs/adr/0003-json-sqlite-persistence-boundary.md)** on YAGNI grounds. Platform display names resolve live
from RomM; sync exclusion is the user-intent `enabled_platforms` config in `settings.json`, not per-platform local
state. A `Platform` aggregate is reintroduced only when a concrete need lands (the standalone-emulator roadmap), not
speculatively.

### Platform folder (fs_slug)

The folder RomM keeps a platform's games and firmware in, its `fs_slug` (e.g. `gc`, `gamecube`). Unlike the
**platform_slug** it names one platform, so what Tender keeps per platform rather than per console is keyed by it: the
**firmware store**'s folders and records (`platform_folder`), the folder a game's platform is in
(`roms.platform_fs_slug`), the per-platform sync stamp (`platform_sync_state.platform_folder`), the platforms a sync run
lists, reads and processes, the `platform_names` cache, the rows of the Platforms tab, the per-platform emulator pick
(`platform_cores`), the older BIOS download records (`downloaded_bios.platform_folder`) and the per-platform sync
toggles (`enabled_platforms`) (#2452 D1, D6, D7, D8). It is never replaced by the slug where it is not known (#2223
D45): a game with none recorded counts as on a platform the run did not read (#2452 D5). Such a game's per-platform pick
is the exception: it is read, in turn, under its slug and from the one platform kept for that slug (#2452 D15). One
older download record is an exception too: kept under a slug that is no listed platform's own folder, it stays there
while nothing places it — several platforms share the slug, or its place records another file of that name — and each
page of that slug offers it (#2452 D6). _Avoid_: calling a system's ROM folder on this machine the platform folder; that
folder is the resolver's answer.

### Platform system

The system a RomM platform's games belong to in one emulator source — `snes`, `psx` — as that source answers the
resolver's platform question asked with RomM's slug and the platform's folder in RomM as two (source, key) pairs — the
folder a game lies in, or the one a page is about, never another folder of the same slug
([#2217](https://github.com/danielcopper/romm-tender/issues/2217) D16). Never RomM's slug or folder taken as a system's
name, and never read from a table of Tender's own; a platform can be one system in RetroDECK and another in EmuDeck, and
every later question names it as the answer named it. Only one switched-on system is taken; where the pairs leave
**several**, Tender asks every later question with the pairs and picks one only for the folder a download lands in: the
one Tender 0.33.1 used for RomM's slug — a few of its own names, else the slug itself — where it is among them, until
downloads land in Tender's own library ([ADR-0010](docs/adr/0010-normalize-romm-slug-to-retrodeck-system.md)); where it
is not, nothing is downloaded. The games are linked into no frontend folder. Where those systems answer alike
(**unanimous**) the platform's emulator list and BIOS answer are their shared ones, and no game is started through the
shared answer yet ([#2225](https://github.com/danielcopper/romm-tender/issues/2225) D8,
[#2751](https://github.com/danielcopper/romm-tender/issues/2751) D3, D4). Where there is none, the platform is one
Tender **cannot match**, one whose slug and folder in RomM **contradict** each other, one the source has **no system**
for, one whose system is **not set up** on this machine, or one with none switched on and a **switched-off** one
([#2751](https://github.com/danielcopper/romm-tender/issues/2751) D2), and nothing of it is downloaded. An installed
game keeps the system its install record holds. Rules:
[core-emulator-selection.md](docs/architecture/core-emulator-selection.md#a-platforms-system). _Avoid_: platform map,
mapped system — the names behind a download's folder only choose among the systems answered; they never say what a
platform is.

### Core / program / foreign core (what an emulator entry launches)

What a catalogue entry launches, as the resolver states it (its `kind`), in Tender's words — `EmulatorOption.kind` and
the picker payload's `kind`. Tender reads none of it off the command text.

- **Core** — RetroArch loads a core of this machine. `core_so` names it (bare, no `.so`), and `core_path` is the file
  ES-DE's own core lookup finds, which the resolver's command names. A command that passes RetroArch more than its core
  (FinalBurn Neo's `--subsystem neocd` on Neo Geo CD) is a core all the same.
- **Program** — an emulator program of its own (PCSX2, RPCS3, Dolphin); no `core_so`.
- **Foreign core** — a RetroArch launch naming a core file this machine cannot load (EmuDeck's `n3ds` overlay names
  Windows `.dll` cores). Marked and nothing more (#2195 D17).

_Avoid_: `libretro` and `standalone` as values of this — they are the resolver's words, read only where its answer is
read, and standalone is also the panel bundle's name (**standalone bundle**). Not **entry kind**, which is a filesystem
entry's `file` / `dir` / `link`.

### Emulator override vs default core vs launching emulator

Three distinct notions in core selection, kept separate because they have different owners and lifetimes:

- **Default core** — the emulator RetroDECK declares for a platform (in `es_systems.xml`) — see **default emulator** for
  the precise selection rule, which may resolve to a RetroArch core **or** a standalone emulator. RetroDECK-owned; it
  can change on a RetroDECK update. Tender reads it live and **never stores** it — a stored copy would go stale.
- **Emulator override** — a deliberate user choice to deviate from the default core, at **per-game** or **per-platform**
  scope. Tender owns the override and stores **only the deviation**; the absence of an override means "follow the
  default." A core the user picks inside ES-DE's own UI is _not_ an emulator override in this sense — it is ES-DE's
  state, which Tender does not own.
- **Launching emulator** — the one emulator a ROM actually launches with: the per-game **emulator override** when one
  exists, else the **platform pick**, else the **default core** — and **whatever kind it is**, a core entry or a
  program, which is why it is not named after either. One resolver answers it for both the launch and every read
  consumer (BIOS requirement, save path, game-detail badge), so the launched emulator never diverges from what those
  reads assume. On the wire the pair is still spelled `active_core` / `active_core_label`, and `active_core` there is
  the **emulator identity** rather than a core file: `core_so` is absent for every program, so a reader reaching for it
  answers `None` for one and treats a program pick as an emulator nothing identified — the degradation the identity work
  removed. A launch with no identity is answered as not established (#2190 D26). _Avoid_: **active core** for this, and
  "required by active core" for the row axis, which is **required by the launching emulator** — the field it expands is
  spelled `required_by_active` and carries no "core" at all, so the expansion added the one word that is wrong over a
  program pick. The identifiers `active_core`, `active_core_label` and `required_by_active` keep their spellings; the
  prose around them does not expand them into a core.
- **Platform pick** — the same resolution asked of a PLATFORM rather than a ROM, so with no per-game layer to apply: the
  per-platform override while its label still names an entry, whatever that entry's state, else the default emulator
  (#2195 D23). It is one pick with two projections — the name a surface displays, and the **emulator identity** its BIOS
  answers key on — and resolving those separately is what let one pane name an emulator and judge by another.
- **Emulator identity** — which emulator an answer is about, in the spelling its own launch command uses: a core entry's
  core file basename (`dolphin_libretro.so`), a program's own command name (`DUCKSTATION`, `PCSX2`). The resolver states
  it on both the emulator catalogue and the firmware answer, which is what lets a pick be matched against the firmware
  answer it should be judged by. It is not the **label** — ES-DE lists one `pcsx2_libretro.so` as both `LRPS2` and
  `PCSX2`, so a label names a launch row and two rows can be one emulator — and it is not `core_so`, which no program
  has. Absent where the resolver could not identify the emulator behind a row, and nothing may be scoped to it then.

### Emulator source

Where Tender gets an emulator from: RetroDECK, EmuDeck, a RetroArch without a frontend, or a standalone emulator.
emu-atlas calls it an installation; Tender does not, because "install" already names Tender's own installation and a
downloaded game (`RomInstall`). Each source is asked through emu-atlas's common interface, has a switch in the settings,
and has a place in the **emulator source order**
([ADR-0042](docs/adr/0042-tender-takes-emulator-answers-starts-emulators-and-keeps-its-own-store.md)). _Avoid_:
installation, arrangement, frontend (a RetroArch without a frontend is a source too).

### Emulator source order

The order in which the emulator sources are used — RetroDECK → EmuDeck → RetroArch (Flatpak) → RetroArch (native) →
standalone unless the user changes it under Settings › Emulator sources. Which source answers for a game is the
**answering source**; the order decides it only where no switched-on source is one Tender starts games through.

### Answering source

The one emulator source a game's emulator, firmware and save answers come from: the first switched-on source Tender
starts games through — RetroDECK, wherever it stands in the order — or, without one, the first switched-on source in the
**emulator source order**, which answers for a start through that source's own frontend. There is none where no source
is detected or every detected one is switched off, and the pages say which of the two
(`domain/emulator_sources.py::answering_source`).

### Root (of an emulator source): read / frontend default / assumed

A source's installation folder, ROM folder, BIOS folder and saves folder, each with where emu-atlas got its path:
**read** from the source's own settings, the **frontend default** ES-DE falls back on for an empty ROM folder setting,
or **assumed** where nothing on the machine names it and emu-atlas fell back on the source's usual layout. Tender uses a
read root and a frontend default, and an assumed one for nothing; a system's ROM folder goes with the ROM root
(`domain/source_roots.py`, [#2294](https://github.com/danielcopper/romm-tender/issues/2294)). The pages say "its
settings file does not name its … folder" for an assumed root, unless a notice that the settings file is missing, cannot
be read or is damaged, or that the source is not set up, already says why. _Avoid_: default folder, which a frontend
default also is.

### Not supported vs not established

Two different absences of an answer. **Not supported**: emu-atlas has no knowledge for this at all (an emulator it has
no card for, a kind of source it does not know). **Not established**: it knows the question but could not answer it on
this machine (a file it could not read, a setting it does not interpret). Both are said, never guessed past; neither is
"no".

### Wanted (firmware): needed / optional / not needed / unknown

What the machine says about one firmware file on a platform's list. The first two are the resolver's per-file answer —
an installed emulator will not run without it (**needed**), or can use it and will run without it (**optional**). The
last two are not properties of the file at all but of the **reading**, and the reading is scoped to the ONE emulator the
game will launch with: it stated what it wants and did not name this file (**not needed**), versus it could not be asked
(**unknown**) — a core shipping without its declaration, a standalone emulator the resolver has no card for, an
**emulator identity** it could not establish, or a configuration it could not read. An emulator the platform also offers
and this launch does not use never makes the answer doubtful.

Keeping the last two apart is the whole point of the vocabulary — "nothing wants this" is a finished answer and "nothing
could be established" is the absence of one, and a single boolean called both _not required_. On a row an emulator
declares, **wanted** is the need of the emulator whose list the row is on — the launching emulator's on its own rows,
the shown emulator's where a BIOS table shows another; on a library file nobody declares it is the machine's answer. The
launch-scoped question is **required by the launching emulator**, which the counts a sentence words are taken over. The
foil to **BIOS level** (the resolver's readiness verdict for the launching emulator: unknown / ok / partial / missing).

A wanted file need not be one the RomM library holds — the two sets overlap without either containing the other, and a
platform's list is their **union**. A row the library does not hold is marked **not on server**: where the launching
emulator requires it, it counts in the required counts like any other prerequisite, and it never counts towards a
download or a progress ratio, because nothing in Tender can fetch it.

### Row verdict (firmware): met / unmet / withheld

Whether one row's requirement is met: the resolver's own verdict over that file, read at the place the launching
emulator opens it — never presence. A wrong image is there and unmet; a file the resolver could not compare is there and
withheld. A **folder declaration** is one row per file of it — each library file the resolver recognises for the folder,
and each file lying in it that the resolver makes a statement about — each with the resolver's verdict over that file,
and the folder's own verdict — what it _holds_ — counts once as one requirement; RetroDECK links LRPS2's `pcsx2/bios`
onto the BIOS root, so the folder is there on every install, and where nothing lies in it and no library file is
recognised for it, one row stands for the folder with that verdict, until a file of the folder has a row of its own. The
rows a launch reads are the **launching emulator**'s own requirements, each at the place the resolver names for that
emulator: with YabaSanshiro launching Saturn, `saturn_bios.bin` is the file directly under the BIOS root, whatever lies
under Kronos's `kronos/`. Every statement below is scoped to a **required by the launching emulator** row first, and the
library's own held/offered ratio is a third axis again, counting what the RomM library holds rather than what is met.

- **met** — raises `required_downloaded`, the "in place" a sentence counts. The resolver established that the right file
  is where the emulator opens it — or, for a declared folder, that an image inside passes the emulator's own check. A
  library file no emulator declares is no requirement of anything, so the resolver has no verdict for it, and its row
  has none; it says only whether this platform's firmware store holds it.
- **unmet** — the resolver showed the requirement is not met: the file is absent, the bytes are the wrong image, the
  emulator refuses it on its size, or something of the wrong shape is at the place. Worded with which of these it is.
- **withheld** — the resolver established neither: the file could not be recognised, read or compared, a folder stands
  where the emulator opens a file, or the place could not be looked at at all. A place the resolver could not look at is
  never read as missing.

No colour is computed from these: the **BIOS level** is the resolver's verdict over the emulator, and a row's verdict is
what the sentence beside it counts and what the row's own mark shows. The CAUSE of a withheld or unmet verdict is read
off the row's **byte reading** and the resolver's **caveat codes**, because the verdict is deliberately the answer
alone.

### Byte reading (firmware): what became of a row's bytes

What the reading DID to a declared file, carried on the row beside its **verdict** in the resolver's own vocabulary and
never re-derived here — but for `rejected`, Tender's own word, read off a folder file's verdict (below). It answers a
different question: the verdict says whether the requirement is met, this says what was done to establish it.

It is needed because a withheld verdict has several causes and one of them is not a withholding at all. A file the
emulator **read and does not recognise** was checked — DuckStation boots such an image and calls it an unknown BIOS — so
the verdict stays withheld while "could not be checked" is simply untrue of it. Beside that sit a file whose **bytes did
not come back**, which is a statement about Tender's own read and no evidence the launch cannot read it, and one the
emulator **refuses** on its size before reading a byte, which arrives with the verdict already unmet and needs the
reason rather than a verdict, and one that is there and is **not the image** the emulator expects, which arrives unmet
too and is worded as the wrong file rather than as one that is missing. A file in a declared folder the emulator's own
test read and **turned down** is a wrong file too, worded as not an image the emulator accepts; that word, `rejected`,
is Tender's own, since the resolver states it only as the file's verdict (#2191 D41). Everything else — the bytes
matched, nothing asked — leaves the row to the axes it always had.

Where each of these is worded is `frontend/src/utils/biosFileNote.ts`, the one place both surfaces derive a row's note
from. The platform pane's **Contents** column words every value, from the same module (`contentsWords`): right file,
wrong file (not the image expected, or not an image accepted), refused, not comparable, not recognised, could not be
read, not checked, not established. The mark in its `On disk` cell stays the verdict alone, so the two columns explain
each other.

### One-of group (firmware): met / partial / unmet / unknown

A firmware requirement a launch meets with exactly **one** of several files, chosen by the **console region** of the
disc being booted — Beetle PSX opens `scph5500.bin` for a Japan disc, `scph5501.bin` for USA and `scph5502.bin` for
Europe. The resolver states it as a group of **options**, each naming the console regions whose launch opens it, the
regions disjoint across the options; one file may stand under two options and then serves both their regions. Where the
core finds its image by searching the BIOS folder, the image the search found is one option serving every region the
search answered for — all of them for SwanStation, where no region's own setting settled it first.

The group is **one requirement**, however many options it lists. It counts once in **required by the launching
emulator**'s count, and only as held where it is **met**. Its options are rows like any other, and an option never makes
its row required — an option is needed only where its region is the launch's, which no per-file answer can say. A file
that is a plain declaration and an option is one row.

Judged region by region, each region the group speaks about is **covered** (an option serving it is in place),
**missing** (its option is shown not to be, or the resolver stated nothing boots for it) or **unchecked** (an option
serving it is there and could not be read, the resolver named it as resting on a read that settled nothing, or it is a
region of the emulator's route the group carries no option for, which the resolver names as `unstated` — named after
every group sentence wherever no game region narrows the group, whatever the group's state; a line a missing plain
required file words names none). The state follows:

- **met** — every region is covered. Never over an unchecked one.
- **partial** — some region is covered and some is missing. Counted as not met. Where the resolver's verdict is open
  because of the disc's region alone the **BIOS level** is `partial`, the platform page's amber; anything else open
  beside it leaves the level the resolver's `unknown`.
- **unmet** — no option is in place or might be. The resolver's verdict is not met, so the **BIOS level** is `missing`;
  an unchecked region does not lift it.
- **unknown** — an option is there and unread and no region is covered, or an unchecked region stands beside covered
  ones and none is missing. A declined verdict, like a withheld required row; never folded into a colour of its own.
  Where nothing is covered, an unread option makes it unknown even beside regions shown missing: the headline is grey,
  and the rows of those regions stay red. With a region covered, one shown missing makes it **partial** whatever else is
  unread.

On the game page the group is judged for the game's own console regions alone, mapped from RomM's region names (the
mapping is the user guide's,
[When the console needs a BIOS image](docs/user-guide/bios-management.md#when-the-console-needs-a-bios-image)): covered
where any of them is, missing where they are shown to be, unknown otherwise. A game whose regions map onto none — World,
Asia, Korea, Brazil, none recorded — takes the platform's verdict.

Scoped to the **launching emulator**, like **required by the launching emulator**: the group is that emulator's, and a
platform's other emulators' groups are shown where a BIOS table shows that emulator. Nothing in the vocabulary is
PlayStation's — every group the resolver states for any console is judged the same way. _Avoid_: candidate, spare — the
words of the file-by-file reading this replaced.

### Console region (firmware)

The region a console boots a disc as — `ntsc-j`, `ntsc-u`, `pal` in the resolver's spelling, worded to a user as Japan,
USA and Europe, the names RomM gives a game's region and the emulators' BIOS descriptions use (`PS1 US BIOS`). It is the
selector a **one-of group** is judged over. _Avoid_ in user-facing text: North America, NTSC-U, NTSC-J, PAL. Not RomM's
region, which is a release's name tag (`USA`, `Germany`, `World`) and maps onto at most one console region each; RomM's
that map onto none leave the game's console region unknown.

### How an emulator finds its firmware (firmware): by name / by name, then by content / not established

The resolver's world knowledge about an emulator's code (`locating`): whether the names it declares are what a launch
opens. **By name** — the declared list is the whole requirement, and the line counts the files it "opens by name". **By
name, then by content** — a configured name first, then a search of the BIOS folder that recognises an image by its
bytes, so a file the declaration never names may serve; the line states what the search found, where the resolver states
it, rather than counting it, and otherwise counts the files the emulator "requires" — never what it "opens by name".
**Not established** — nobody has read how it does it, so the declared list is a lower bound of unknown kind; the line
counts what it "lists as required" and says how it finds its BIOS has not been established. It words the answer and
never moves the **BIOS level**, which stays the resolver's verdict. A word the resolver states that this list does not
know reads as not established.

### Console's need for an image (firmware)

That the console a game launches on does not start without a firmware image the launching emulator does not carry
itself. A `.info` marks each file **needed** or **optional** and nothing else — no way to say the console will not boot
without one of them — so the resolver answers this from a source-cited table of world knowledge, per system
(`system_firmware`), marked on the answer where it stated something (`system-firmware-world-knowledge`). It weighs that
need into its own verdict, so the **BIOS level** already carries it: Tender keeps no reading of its own over it.

It reaches a surface only as words, under a verdict that is not met: "PlayStation does not start without a BIOS image,
and none of the five SwanStation knows is in place". That the console needs one comes from the resolver's table; which
image is in place comes from the **row verdicts**, never from presence; whether the console's image is shown absent —
the fact a game's page reads red on whatever the game's region — is the resolver's console-level verdict
(`system_firmware_met`), never inferred from a group or the rows. An emulator that names no image at all gets the need
without a count, and the search's own statement after it: "PlayStation does not start without a BIOS image — DuckStation
(Standalone) found no BIOS image in bios/". A system the table records nothing about is an unasked question and is never
read as "this console needs no firmware".

### Declaration register (firmware): read / packaged

How the emulator that supplied a firmware row's **description** stated what it wants — the resolver's own word, carried
verbatim onto the row. **read** is a libretro core's own description file, read off the machine beside it, and its prose
is the packager's LABEL for the file: `(PS1 JP BIOS)` on a row named `scph5500.bin`, a region the name never states.
**packaged** is the card the resolver keeps for an emulator shipping no declaration of its own, and its prose is the
resolver explaining the REQUIREMENT in whole sentences. One field, two kinds of writing, and only the first is shown on
a row: the second is a paragraph on a line sized for a label, and it broke off mid-sentence on the platform pane and
filled the row on the game page.

It is the register of the ONE entry the description came from — each row is one emulator's own requirement, so the prose
is that emulator's — and never a property of the file, the row or the emulator behind it. The resolver states three
further words (`absent`, `unreadable`, `unsupported`), none of which can reach a row: an entry in one of those states
carries no requirement, so it declares no file. A row nothing declared states no register at all, and its description is
its own file name.

### Library inventory (firmware): offered / held

What the RomM library has for a platform, and how much of it is on this machine — the third counted set beside the
**required by the launching emulator** files and the **console's need for an image**. **offered** (`server_count`) is
every firmware file the library holds for the platform; **held** (`local_count`) is how many of those Tender found at
their destination. Both are counted over the library's files alone, so a row the library does not have — **not on
server** — is in neither, however required it is. The code calls the pair the **held/offered ratio**.

It is a progress bar over a set the user can finish, not a readiness claim, which is why nothing about it keys off
whether a **row verdict** is met: `held` answers whether something is at the destination, and for a **folder
declaration** that is precisely what a verdict is not. Both surfaces render it behind the readiness sentence as
`(1/20 RomM library files)`, naming its set because the sentence in front counts another
(`docs/architecture/qam-panel.md`, BIOS files). What they render is the held/offered ratio narrowed to the rows whose
verdict was established (`ratio_server_count` / `ratio_local_count`): a row that reads "could not be established" is no
file missing, and where no row was established there is no ratio. The level, its label and the download buttons keep
counting every row the library holds.

### Firmware store

Tender's own store of the BIOS files it downloads from RomM, in `Tender/bios/<the platform's folder in RomM>/` under
each file's name in RomM, reaching each emulator source through a link at the place emu-atlas names
([ADR-0042](docs/adr/0042-tender-takes-emulator-answers-starts-emulators-and-keeps-its-own-store.md)). A file is held
once per platform it was downloaded for, never once for the whole machine (#2191 D3). A **link** of Tender's is an
absolute symlink at such a place, pointing at a store file; it is Tender's own when it points at a store file Tender has
recorded. _Avoid_: placement for the link itself (a placement is the resolver's answer about where an emulator opens a
file).

### Default emulator

The emulator a ROM launches with absent any per-game or per-platform **emulator override**: the **shipped default** —
the entry a source ships first for a system, the lowest `declared_index` the resolver states — whatever its state (#2195
D7). An entry the resolver gives no complete command for, or one that is not installed, stays the default; only one
whose installation could not be established is never the default by itself, and then there is none until the user picks
(D9). It may be a **RetroArch core** or a **standalone emulator**. A choice made inside ES-DE never becomes it (see
**chosen in ES-DE**). _Avoid_: "the first bakeable entry", the rule it replaced
([ADR-0020](docs/adr/0020-live-es-systems-emulator-resolution.md), as amended).

**Tender's default** is the default emulator of the first switched-on source in the **emulator source order** that
offers one for the platform (D4) — EmuDeck's where EmuDeck stands first. Each source's own default is that source's
shipped default.

### Chosen in ES-DE

An emulator the user chose for a system or a game inside ES-DE (`alternativeEmulator`, a per-game `altemulator`), which
the resolver states and Tender shows beside its own choice. It is ES-DE's state: it never becomes the **default
emulator** and never decides which emulator Tender starts (#2195 D7,
[ADR-0012](docs/adr/0012-plugin-owns-core-selection-always-e-no-gamelist.md)).

### Stored pick

A per-game or per-platform **emulator override** as Tender stores it: the entry's label, with the kind of the **emulator
source** it was chosen from (#2195 D20). It stands while its label names an entry, whatever that entry's state (D23). A
**vanished pick** is a stored pick whose label no longer names an entry in its source: Tender takes the next layer and
says so — "Your choice '…' no longer exists in …" — rather than switching silently (D5).

### Disc

The launchable unit of a multi-disc ROM: a single-disc **container** file the emulator opens directly — a single-file
image (`.chd`, `.iso`, `.cdi`, `.gcm`, `.rvz`, `.wbfs`, `.wia`, `.gcz`, `.ciso`, `.cso`, `.pbp`) or the descriptor of a
multi-track set (`.cue`, `.gdi`, `.ccd`, `.toc`, `.mds`) — `DISC_IMAGE_EXTENSIONS`, `domain/disc_formats.py`. A disc is
**not** one of its track files (`.bin`, `.raw`, `.img`, `.sub`, `.mdf` — raw track data, never launched directly: a
`.cue`, `.gdi` or `.toc` lists them, a `.ccd` or `.mds` pairs with them by sharing their basename) and **not** the
`.m3u` playlist (which points at several discs); two descriptors of the same disc are one disc. When a bin/cue PS1 game
ships both files, the disc is the `.cue`, never the `.bin`. The foil to **disc-image format** (the file-shape category)
and **selected disc** (the user's per-game pick among the discs).

### Disc-image format

The format-semantic, emulator-independent category "this file shape is a launchable disc image" — the hardcoded set
`DISC_IMAGE_EXTENSIONS` (`domain/disc_formats.py`), the formats **disc** lists. Whether a single `.zip` is unpacked is
asked of the same set (**served shape**). It answers _is this a disc image?_, which es_systems cannot: es_systems is a
flat per-system accept-list with no per-token role metadata, so it can say a system _accepts_ `.cue` but never that
`.cue` is a disc while `.bin` is its sidecar. The set is intersected with the system's **live** es_systems accept-list
at enumeration time, so the hardcoded knowledge supplies disc _identity_ and es_systems supplies per-system _capability_
— two different questions with two different owners
([ADR-0014](docs/adr/0014-per-game-disc-selection-in-db-applied-as-bake-time-launch-path-override.md)).

### Selected disc

A user's per-game pick of **which disc launches** for a multi-disc ROM, stored as the disc's **basename** on
`roms.selected_disc` (nullable). It mirrors the per-game **emulator override** exactly: NULL means "follow the default"
(the install's `.m3u` when `file_path` is one, else the first enumerated disc), only `pin_selected_disc` /
`clear_selected_disc` write it, it is **excluded from the sync UPSERT** so a re-sync never resets it, and it anchors on
`roms` so it survives uninstall/reinstall and home migration. Applied as a **launch-path override** — it changes only
the path a start is asked with, never `RomInstall.file_path`, structurally identical to how the override changes the
entry without touching `file_path`
([ADR-0014](docs/adr/0014-per-game-disc-selection-in-db-applied-as-bake-time-launch-path-override.md)). A stale pin (the
disc no longer present) degrades to the default with a WARNING, never fatal.

### Save answer

What one ROM's save consists of, where the emulator keeps it, and whether Tender may carry it —
`domain.save_answer.SaveAnswer`, read live off the machine by the vendored resolver through `adapters/atlas_saves.py`.
It replaced a per-system extension table Tender maintained by hand. Its **directory** is where a sync, a probe, the
adoption rename and the [directory follow](#answered-save-directory) look; an answer with no directory is never given
one by a guess.

The answer also says which anchor that directory hangs off (`root_kind`). Where an answer that would otherwise be
syncable is anchored **beside the game's content** (RetroArch's "Write Saves to Content Directory" is the usual cause),
save sync stays off for that ROM. Any other answer anchored there — a save **inside** the content file, writes discarded
— refuses for its own reason, by the **save state** below.

An answer is about one **ROM** and one **emulator**, never a platform (see
[Save scope](#save-scope-per-rom-and-per-emulator-never-per-platform)), and it names the files, their directory, their
roles, the holes left in any name, and the resolver's caveat codes. A file whose role is the emulator's
**configuration** rather than the player's **progress** — Saturn's `.smpc` — is named on the answer and **not carried**;
a directory move still moves it, because splitting one save across two directories breaks the game. Each named file
carries a `carried` flag, named for the RULE and not for the file: it says save sync carries this name, which is a
different claim from "this file is in sync".

**An answer is not always about a file that exists.** A ROM the library holds but has not installed is asked about the
path it WOULD occupy, because `roms.fs_name` carries the extension the answer turns on; every name in such an answer is
a prediction. `content_installed` says which it is, and a surface that renders the names without reading it tells a user
their uninstalled game already has save files.

### Save state: per-game files / shared / inside the content / hole / not established / saves root missing / place not read

The seven values a save answer classifies a ROM into, **exactly one of which holds**. Only the first is a save Tender
can carry; the other six **refuse** — the sync probes no path and writes no sync state. Five refuse with the benign
skip; saves root missing refuses as a failure, `saves_root_missing`. A refusing answer can still have its directory
recorded as the [answered save directory](#answered-save-directory), which is not sync state.

- **per-game files** — the answer names concrete files with no hole. Sync as usual, any number of files.
- **shared** — the emulator's granularity is a shared card or a shared file, so one file holds many games' progress and
  a per-game sync would carry another game's save onto this ROM's record.
- **inside the content** — the save is written into the game file itself. There is nothing separate to carry.
- **hole** — the shape is known, but part of the path or the name is the game's own identity, or the folder the game is
  started from, which nothing here supplies. Flycast needs a `save_id` in the filename; Dolphin needs the `region` in
  the directory; a RetroArch save folder set as a relative path needs the starting folder (`cwd`).
- **not established** — nobody established what this emulator writes, or the directory is known and the names in it are
  not, or no question reached the resolver at all. **These are three shapes, `nothing_established`, `directory_known`
  and `not_asked`, and they stay apart**: they are different sentences to a reader, and collapsing them claims ignorance
  about a folder we can point at, or claims a refusal where nobody was ever asked.
- **saves root missing** — the emulator source read its saves folder from its settings and reports it missing, so a sync
  would create it on internal storage. This one is about the source rather than the emulator; the folder is never
  created, and the sync refuses as a failure rather than with the benign skip.
- **place not read** — the answer says its place was not read from the emulator's own settings: the settings file is
  missing or cannot be read, or the source is not set up, so the emulator's defaults stand in. RetroDECK's and EmuDeck's
  marker findings alone are not this.

Detail, including which systems land where on a stock RetroDECK, is in
[Save sync coverage](docs/architecture/save-sync-coverage.md).

### Save scope: per ROM and per emulator, never per platform

A save answer is about **one ROM** and **the emulator that would launch it**, and means nothing without both.

The emulator half: PS2 is not unsupported — **standalone PCSX2** is, because it keeps two shared memory cards, and a
libretro core for the same platform can answer per-game.

The ROM half: the answer turns on the **content file's own extension**. An Amiga `.adf` keeps its save inside the disk
image, an Amiga `.lha` states a directory whose file names PUAE does not list, and an `.hdf` establishes nothing; a Sega
CD `.chd` is a shared BRAM card where a `.bin` is a per-game `.srm`. So every question carries the ROM's real content
path — `RomInstall.file_path` when installed, the path built from `roms.fs_name` when not — and a synthetic stem is
never an acceptable stand-in, because it answers a different question in a shape that looks like an answer to this one.

So a save state is never reported for a platform, and whatever carries one names the emulator it is about.

This is why the question goes to the **catalogue entry** Tender resolved for this ROM (the label `ActiveCoreResolver`
produced, which is the entry the start asks for) rather than to a bare core: a standalone emulator answers for itself.

### Answered save directory

The directory the resolver last answered for one ROM's save — `AnsweredSaveDirectory`, one row per ROM in
`answered_save_directories`. It is compared with today's answer to notice that the game's save directory moved, and read
as the source of the move that follows; it is never where a sync or a probe looks — that is always today's answer. How a
moved directory is followed:
[Following a moved save directory](docs/architecture/save-file-sync-architecture.md#following-a-moved-save-directory).

_Avoid_: "recorded save directory" as a location, and "save-sort migration" — nothing migrates a layout; each game's
files are followed.

### Save-sync slot

A named channel for a ROM's saves (e.g. `default`). **Every slot is a real, addressable name** — the active slot for a
ROM is recorded on its `RomSaveSyncState`, and `default_slot` (a `settings.json` config value, per #822) is the slot a
newly-tracked ROM starts on. Slots let the same ROM carry distinct save sets without clobbering one another. Confirming
a slot (`confirm_slot(...)`) is an explicit user/flow decision that requires a real slot name — Tender never silently
adopts a foreign slot, and it never confirms a ROM onto the legacy `slot:null`. The legacy `slot:null` is **retired as a
confirmable target** (#1276 / ADR-0017): it survives only as a one-time migration **source** — the Slot Setup Wizard
offers to copy a game's slot-less saves into a named slot, leaving the originals where they are in RomM — and is never a
ROM's active slot. RomM still creates slot-less saves, from a manual upload without a slot. The user sees the bucket as
the **Manual archive**, RomM's own word for it (`frontend/src/locales/en_US/rom.json`, `upload-slot-hint`, at RomM
5.3.1); `legacy` stays the word in code. A `null` slot is never the same as `"default"`.

### Baseline

The last-synced reference point recorded for a tracked save file — captured in a `FileSyncState` value object
(filename + hash + `tracked_save_id`). The newest-wins matrix diffs the current local and remote state against the
baseline to detect drift on the next sync. Adopting a baseline (`adopt_baseline(...)`) is how a file becomes tracked.

### Newest-wins matrix

The save-sync conflict-resolution model (`services/saves/sync_engine/`). For each tracked file it evaluates local vs
remote vs **baseline** and decides from what changed on each side since the last sync, rather than blindly mirroring one
direction. Where both sides changed to different content, or a local save of unknown provenance meets a different server
save, or a local save looks emptied or cut short, it asks the user; modification times are compared only where nothing
else orders the two sides. The "matrix" is the per-file evaluation table that drives the actual upload / download /
no-op dispatch for a ROM's sync run; what a dispatched action moves is the **save transfer**'s.

### Save backup

A local save file Tender moves into the `.romm-backup` folder beside it before Tender itself replaces or removes it —
`SaveBackup` (`services/saves/save_backup.py`), the one funnel every such path goes through. Deleting local saves — a
game's or a whole platform's — which the user asks for, removes them outright. Which paths take a backup, how a backup
is named and how many are kept:
[Inside `.romm-backup` — naming and retention](docs/architecture/save-file-sync-architecture.md#inside-romm-backup-naming-and-retention)
and the save-sync page's Implementation section.

_Avoid_: "quarantine" for this — the word is the playtime outbox's (a row dropped after its retry ceiling) and the
corrupt-settings file's.

### Save transfer

The steps that move one save file between this device and RomM, or tell RomM what this device already holds, together
with the record of what moved — `SaveTransfer` (`services/saves/save_transfer.py`): downloading a server save (backing
the local file up first), uploading a local one, acknowledging a head adopted without a transfer, adopting a head the
local file is identical to, and fetching a server copy to compare or to place. A download or an upload records the sync
boundary on the ROM's state in the same step, so no caller transfers without recording; a fetched server copy records
nothing and names no device. Which transfer a file needs is the **newest-wins matrix**'s decision, not the transfer's.

### SyncRun

One library-sync operation modelled as a first-class aggregate (`domain/sync_run.py`, `sync_runs` table) — a `running` →
`completed` / `cancelled` / `interrupted` / `paused` / `errored` state machine carrying `started_at` / `finished_at`,
the planned platform/ROM counts, and the lists of platforms/collections actually completed. The terminal transition
happens exactly once and is irreversible, and the four stopped terminals are deliberately distinct: `cancelled` is the
user's own Cancel, `interrupted` an external death (the frontend stopped responding), `paused` a deliberate
session-budget stop at a chunk boundary, and `errored` a failure. Replaces the scattered JSON scalars `last_sync`,
`sync_stats`, `last_synced_platforms`, `last_synced_collections`. One row per sync (inserted at apply-start, finalized
at the end). The "how many ROMs" figure is **not** stored on it — that is a live `len(registry)` count computed at read
time.

### Active session

One play session the frontend is currently tracking: `{appId, romId, startMs}` in `sessionManager`'s map, keyed by the
Steam app that opened it. There is one entry **per running app**, not one overall — two RomM games at once are two
active sessions, each finalizing on its own app's exit. An active session is opened by a game-start notification or by
reload-adoption, and its durable counterpart is the `last_session_start` marker on the ROM's `rom_playtime` row plus the
`romm-tender:active-session` breadcrumb that lets the panel load after a JS-context rebuild adopt it. "Active" is about
the frontend's tracking, not about foreground/focus — a backgrounded game's session is still active.

### Unbind / stale / prune

Three deliberately-distinct ROM-removal notions (see [ADR-0007](docs/adr/0007-rom-retention-identity-anchor.md)):

- **Unbind** — drop a ROM's Steam-shortcut binding (`shortcut_app_id` → NULL, via `Rom.unbind_shortcut()`) while keeping
  its `roms` row and all per-ROM state (install, metadata, playtime, saves). What removing a shortcut does.
- **Stale** — a **bound** ROM that no unit of a sync returned, judged only when the sync was not stopped (→ SyncRun); a
  unit the sync skipped as unchanged counts as returning every ROM it held, except a platform's ROM the user hid in RomM
  whose game the platform's last fetch holds no version of. Triggers the removal of its shortcut — the row is
  **unbound** once the panel reports the shortcut gone — only for a ROM outside what the sync syncs — its platform
  turned off, or RomM still serving it outside every synced collection — or a ROM the user hid in RomM whose game the
  sync did not sync, and never a delete: a ROM RomM no longer serves keeps its binding until the user switches versions
  or runs a **Prune**, until the same dump comes back under a new id, which the binding then moves onto, or until its
  group holds another bound shortcut and converges (→ Convergence). Local playtime/saves must survive either way.
- **Prune** — an explicit, opt-in purge that `DELETE`s the `roms` row, cascading every per-ROM child away atomically.
  The **only** thing that deletes rows. **Clean Up Removed RomM Games** performs it only after fresh exact-ID 404s,
  explicit options, and any enabled recovery bundle have passed their final guards.

### Completion stamp / revoked skip

A platform's **completion stamp** (`PlatformSyncState`) records that its most recent apply ran to completion, with the
fetch generation that apply marked its rows with, and when that apply's fetch started and a checksum of the ROM ids it
returned. It has two uses: it is the incremental skip's sole authority (no stamp, no skip; the skip compares RomM's
answer with the fetch start and the checksum), and removed-game discovery reads its generation as the record of what
RomM's last complete fetch returned. A stamp whose skip is **revoked** (`skip_revoked`) keeps the second use and loses
the first. It is set when games are **unbound** in a way the skip cannot see (and was set once on every stamp by the
upgrade that introduced it), and it lasts until the platform's next apply. Distinct from deleting the stamp, which
removes both uses. A collection's completion stamp records when its apply's fetch started and a checksum of the ids the
collection's listing carried, and it has no revoked state. What sets it and which readers honour it:
[backend-architecture.md](docs/architecture/backend-architecture.md#libraryservice-decomposition-serviceslibrary),
"Incremental skip".

### Recovery bundle

A checksum-verified, atomically sealed pre-mutation snapshot created by explicit Prune. It records the affected local
aggregate state and selected/mandatory recoverable files for manual recovery; it is not a database export or an
automatic restore point. Finalization revalidates both the sealed bytes and their source state before deleting anything.
Bundles are sealed into `recovery/` inside [Tender's folder](#tenders-folder); they are not **records** in that entry's
sense — Tender lists them from the folder and keeps no record of them.

### Tender's folder

`Tender/`, the one folder Tender keeps its own files in, inside a **place** the user chooses: no choice is the internal
default, the home folder (`~/Tender`); a choice holds the place, the **mount point** it lay on and, for a place on a
drive, that drive's kind and name, stored in `settings.json` under `tender_folder` (`domain/tender_folder.py`). Its
subfolders belong to the stores that write them — `recovery/` today. Whenever Tender creates `Tender/`, it writes
`.tender-folder` into it, holding the id Tender keeps in `kv_config`.

Something **recorded under** a folder is what a store keeps a path of there — a download, a firmware file, a save; each
store answers for itself which folders it holds records under, and forgets its records under one when the user asks
(`TenderFolderRecordReader`). The folder is **unreachable** only while something is recorded under it and its drive is
not mounted (told by the mount point), the folder is missing, or it cannot be written. With nothing recorded there it is
never unreachable: a missing folder is created again by the next write, and a write to a drive that is gone is refused
on its own. A **drive** is a writable mount directly under `/run/media/<user>/`. _Avoid_: **library folder** for the
whole of it — the game library is one store inside it.

### Action token

A one-run, one-action lease for a frontend-owned Steam operation during Prune. The frontend must claim the exact token
before touching Steam and complete that same token afterward. Duplicate, stale, unknown, and late unclaimed tokens are
non-authoritative and cannot mutate Steam.

### Prune conflicts: operation / lease / reservation / run claim

The one record of every claim that conflicts with a removed-game cleanup (`PruneConflicts`, `lib/prune_conflicts.py`).
Four kinds of claim:

- **Operation** — a conflicting endpoint's claim, held for the one call, or held on (`hold_until_done`) for the detached
  work that call started (a download, a background save-status check) until that work ends.
- **Lease** — a token the frontend holds for Steam writes that outlive the backend call. It carries a deadline, and the
  frontend renews and releases it. Not an **action token**, which a running cleanup hands the frontend for one Steam
  action of its own.
- **Reservation** — the exclusive start of a cleanup, taken before the start validates its preview.
- **Run claim** — the cleanup's own claim. The prune service registers it when a run starts and releases it when the run
  ends.

A cleanup is **running** while a reservation or a run claim is held, and every conflicting endpoint is refused for that
long. A start is refused while any operation or lease is held. _Avoid_: **admission** for this refusal — that word
already names the host's check of a connection's Host, Origin and token, and other guards in this program.

### Conflict rules

The conditions under which an endpoint is refused before it does anything. An endpoint names the rules that apply to it,
and they are asked in this order:

1. **Update** — an **install attempt** holds the update rule (`blocked_by_update`). Every endpoint that names the
   migration rule names this one too, and so does the migration itself (`migrate_retrodeck_files`).
2. **Folder** — [Tender's folder](#tenders-folder) is unreachable (`folder_unreachable`, with its `state`). The firmware
   use cases that write into the store or link into it name it; an install under the folder is held back on its own
   instead (`InstallBounds`).
3. **Migration** — a RetroDECK home migration is pending (`blocked_by_migration`).
4. **Sync** — a library sync is in flight, running or cancelling (`sync_active`).
5. **Prune** — a removed-game cleanup is running (`prune_active`). An endpoint that names this rule holds an
   **operation** named after itself for as long as its call runs (see **Prune conflicts**).

The first named rule that holds refuses the call before its work runs, and a refused call holds nothing. A cleanup's
exclusive start is asked before all five. A use case asks its endpoint's rules at its entry, so the endpoint only calls
it.

**`<verb>_unchecked`** — the service method an endpoint calls, without that endpoint's rules, for a peer service that
calls it from inside a call that has already answered for its own. _Avoid_: **`do_<verb>`** for it — that names a
synchronous twin run on the executor.

### Game-detail store

The single holder of the state one Steam game page shares across its surfaces (`frontend/src/utils/gameDetailStore.ts`):
the bound `rom_id`, install state, save-sync status, BIOS level and core selection, plus the reads that produce them.
One entry per appId — the first surface to subscribe opens it, the last to unsubscribe closes it, so a page that is off
screen holds nothing and listens to nothing. The `romm_data_changed` DOM bus keeps carrying the notifications and
carries no state: one handler per appId folds an event into the entry, and every subscriber renders from that one fold
rather than from its own copy. Overlapping reads for one appId share a single request, so a payload-less notification
costs one `get_save_status` round-trip however many surfaces are mounted. The foil to a surface's **own** state — the
play row's PLAYTIME / LAST PLAYED pair, which nothing else reads and which stays in the component.

### Collection kind (Standard / Smart / Virtual)

The axis on which a RomM collection is classified for syncing — the internal literal `standard` / `smart` / `virtual`
(the `enabled_collections` bucket keys, `WorkUnit.collection_kind`, and `CollectionSyncState.collection_kind`), whose
values match RomM's own kind labels (Standard / Smart / Virtual); RomM's code calls the first kind `regular`.
**Standard** is a manually-created collection (one of RomM's two owned kinds — its ROM membership is hand-picked; the
auto-managed favorites collection is a Standard one); **Smart** is a saved-search whose membership resolves at query
time, and the other owned kind; **Virtual** is an ownerless grouping RomM derives from game metadata, of which Tender
syncs two `virtual_type`s — `franchise` and `collection` (an IGDB collection). All three are stampable for the
incremental skip. Internal-name history: the first kind was called `user` until #1539 renamed it `standard` (display
"My" → "Standard"). What the QAM calls the kinds is decided in `docs/architecture/qam-panel.md` § Library, not here, and
the literals stay as they are whatever it calls them.

### Collection owner-scope

Whether other users' collections on a shared RomM server are part of this device's sync — the `collection_owner_scope`
setting valued `all` (every collection RomM lists to the signed-in user: their own, and other users' public ones) or
`own` (only their own). **A sync scope, not a filter**: under `own`, a foreign standard or smart collection is hidden
from the list **and** left out of the sync, even one switched on earlier — once the signed-in user's id is known, since
until then no collection counts as foreign. Orthogonal to the collection kind axis: it decides by owner (`is_own` /
`user_id` vs `romm_user_id`), not by kind, and virtual collections have no owner so it never touches them. The stored
values are `own` / `all` whatever the QAM calls them. In the QAM it is the **Other users' collections** toggle; how it
is presented is `docs/architecture/qam-panel.md` § Library. _Avoid_ calling it a filter.

### Collection naming mode (merge / by_label)

How the Steam-collection **name** is formed when RomM collections share a display name across kinds — the
`collection_naming_mode` setting valued `merge` (default) or `by_label`. Under **`merge`**, same-named collections union
into one `RomM: [<name>] (<host>)` Steam collection (#1503). Under **`by_label`**, every kind but Standard gets a **type
label** appended to the name, so collections that share a name but not a type land in Steam collections of their own, a
Standard one under its bare name; the rule and the labels are in `docs/architecture/steam-non-steam-shortcuts.md` §
Collection naming mode. For a virtual collection the type label names its virtual type rather than the kind — franchise
and IGDB-collection are both `kind="virtual"`, distinguished by `virtual_type` (see the **Collection kind** entry above)
— except one of no known type, which gets a fallback label. Computed backend-side at the run finalizer's union key
(`domain/collection_label.py`), so the wire payload stays name→appIds; the mode flip is applied by the ordinary
complete-set reconcile on the next normal sync (no Force Full Sync). Collections whose Steam names come out the same
still union.

### Artwork slot / filled slot / slot outcome / slot choice / automatic / set in Steam / hand-over

An **artwork slot** is one of the five images Steam draws for a shortcut — the hero, the logo, the wide grid and the
icon, which Tender takes from SteamGridDB, and the cover, which the sync takes from RomM unless the user chose one from
SteamGridDB, and which is Tender's pick from SteamGridDB until RomM's arrives (`domain/artwork_slot.py`, `ArtworkSlot`;
the cover has rules of its own). A slot is **filled** when Steam's grid directory holds an image file for it, whoever
put it there — the icon's when the shortcut's icon path is neither empty, the **placeholder icon** nor the **logo
icon**, and, in the grid directory, its file is there — and a filled hero, logo, wide grid or icon is left alone except
by the ARTWORK tab, **Refresh Artwork** and keeping current (for a slot on automatic) and a version switch. A filled
cover is RomM's to replace: the sync replaces it whenever RomM's changes, unless it is chosen or set in Steam; an empty
cover — RomM has none for the game, its download failed or it was removed through Steam — is filled from SteamGridDB
like the other slots, and RomM's cover takes that pick's place once the sync has one (#2381 D24, D27). A **slot
outcome** is what was last found for a ROM's hero, wide grid, logo or icon — `set`, `none` or `refused` — and, for the
cover, `set` for an image from SteamGridDB and `none` where SteamGridDB has no cover (`ArtworkSlotOutcome`). A **slot
choice** is the SteamGridDB image a user chose for one of a ROM's slots in the game page's ARTWORK tab
(`ArtworkSlotChoice`); it stays until the user chooses another or sets the slot back to automatic, or the ROM's
SteamGridDB game changes — the user choosing another game, or RomM's id replacing the one the user chose. A slot with
neither a choice nor an image set in Steam is **automatic**: Tender picks its image — RomM's cover for the cover, with
Tender's pick from SteamGridDB standing in until RomM's arrives, and Tender's pick (`choose_candidate`) for the other
four — and Refresh Artwork may replace it. Tender **keeps it current**: a visit to the game page checks the automatic
slots showing Tender's SteamGridDB image at most once in seven days, and replaces one whose pick is now another image
(`keep_artwork_current`; the time is `roms.artwork_checked_at`); RomM's cover is kept current by the sync instead, which
also puts RomM's cover in place of Tender's SteamGridDB pick once RomM has one. A slot is **set in Steam** when its file
in the grid directory is not Tender's — another extension, or a `.png` whose hash is neither the one Steam last
confirmed Tender set nor that of the image Tender last handed to Steam whose answer is outstanding (the slot's
**hand-over**, `ArtworkSlotHandover`) — or, for the icon, when the shortcut's icon path is not Tender's file; neither
the shortcut artwork job, the sync's cover refresh and cover write, keeping current nor Refresh Artwork replaces such a
slot. A version switch and a sync rebind do, and so does a choice in the ARTWORK tab, after asking — except for the
icon, which it repoints without asking. Detail:
[Game page artwork](docs/architecture/steam-non-steam-shortcuts.md#game-page-artwork). _Avoid_: plain "slot", which
means a **Save-sync slot** or a **Conditional slot**; "picked" for what the user chose, which is Tender's word for its
own pick.

### Shortcut artwork job / placeholder icon / logo icon

The **shortcut artwork job** is the background run that gives every bound shortcut its SteamGridDB icon, wide grid, logo
and cover where the slot is not **filled** and its **slot outcome** does not rule it out
(`services/shortcut_artwork.py`); it is never a step of a sync, and the hero is left to the game page. The **placeholder
icon** is the transparent 1×1 PNG a sync gives each shortcut it mints (an adopted shortcut keeps the icon it has), so
the icon the job sets later replaces one. The **logo icon** is Tender's logo, given where SteamGridDB has no icon for
the game, does not know its id, or the ROM has no SteamGridDB id stored; it means "no SteamGridDB icon to give", never
"not loaded yet", and is not the **logo** slot. Both are stand-ins that leave the icon slot unfilled, so whether the job
asks again is the slot outcome's to say; an icon set by hand fills the slot and is left alone. _Avoid_: "shortcut icon
job": it gives more than the icon. Detail:
[Shortcut artwork](docs/architecture/steam-non-steam-shortcuts.md#shortcut-artwork).

### Surface (bigpicture / desktop)

One of the two UIs Tender draws, each with its own directory under `frontend/src/`: **bigpicture** is the gamepad
surface — the QAM panel and the patch into Steam's game-detail route (`frontend/src/bigpicture/`) — and **desktop** is
the surface drawn into Steam's **desktop client** (`frontend/src/desktop/`). They are **peers, not layers**: the two
share data and logic and almost nothing visual, so neither may import from the other. Anything that turns out to belong
to both moves _down_ rather than sideways: UI into `shared/` (see **Shared (UI layer)**), the rest into `api/`, `utils/`
or `types/`. `import-x/no-restricted-paths` in `frontend/eslint.config.js` refuses a sideways import in either
direction.

The word predates the directories and the older use is still current: `docs/architecture/qam-panel.md` and
`frontend/src/utils/gameDetailStore.ts` call the components subscribed to one game page's **game-detail store** that
page's **surfaces** — an open-ended set ("however many surfaces are mounted"), never a fixed number (see **Game-detail
store**). Every one of them lives inside one surface's directory — `bigpicture/` on Big Picture's game page, `desktop/`
on the desktop client's — so in the sense above they are viewers of one surface, and only the scope tells the readings
apart: a surface of Tender is a directory, a surface of a game page is a component subscribed to that page's game-detail
store. _Avoid_: platform, target; _frontend_ (the whole of `frontend/src/` — both surfaces and everything below them).

### Desktop client

Steam's own window outside Big Picture: the library window a keyboard and mouse drive, which Steam's popup manager lists
under a name starting with `SP Desktop`. It is Steam's, not Tender's; what Tender draws into it is the **desktop
surface** (see **Surface**). _Avoid_: _Desktop Mode_, which on a Steam Deck is the KDE session, not Steam's client.

### Desktop Mode / Gaming Mode

The two kinds of session Steam runs in. **Desktop Mode** is a desktop session — on a Steam Deck the KDE Plasma one — in
which Steam is an ordinary program. **Gaming Mode**, Valve's word, is the gamescope session, where Steam is the whole
interface; _Game Mode_ means the same. The words name the session, never Steam's window: Steam's own window outside Big
Picture is the **desktop client**, and it can be open in either session.

### 64-bit client / 32-bit client

Steam's two builds of its own program: the **64-bit client** runs from `<Steam>/steamrt64/` inside a pressure-vessel
container, the **32-bit client** from `ubuntu12_32/` on the host. _Avoid_: _SteamRT3 client_ and _new client_ in
Tender's own text.

### Focus watcher / pin (forced input id)

The **focus watcher** (`services/controller_focus.py`) tells Steam which controller layout to load for a focused window
Steam cannot attribute itself, because Steam's **64-bit client** cannot attribute a Flatpak's window to its game in
**Desktop Mode**, and hands the choice back once focus leaves it. A **pin** is what `steam://forceinputappid/<id>`
leaves: Steam forces the layout of `<id>` onto every window until another id replaces it. A **release** is `0`, which
hands the choice back to Steam. Detail: [Controller focus in Desktop Mode](docs/architecture/controller-focus.md).
_Avoid_: _input lock_, _controller override_.

### Navigation watcher / restoration ledger

The **navigation watcher** (`frontend/src/desktop/navigationWatcher.ts`) is what the desktop surface adapts Steam's game
page with: it finds the **desktop client**'s window, follows its route to a RomM shortcut's game page, and adapts that
page in passes. The **restoration ledger** (`DomRestorationLedger`) is the record of every change the desktop surface
makes to Steam's desktop window, so each can be given back. Detail:
[How the desktop surface adapts Steam's game page](docs/architecture/desktop-dom-architecture.md). _Avoid_: _DOM
coordinator_, _desktop supervisor_ (earlier names for the watcher).

### Shared (UI layer)

UI that belongs to both surfaces, in `frontend/src/shared/` — today the launch prompts (sync conflict, offline drift,
core change, fallback launch, unchecked source, sync wait), which appear over Big Picture, and over Steam's desktop
client wherever the desktop surface does not draw its own. It sits **below** the surfaces: the surfaces and `index.tsx`
import it; it imports `api/`, `utils/` and `types/`; `utils/` and `api/` may not import it. Not to be confused with the
**shared** save state, where one card or file holds many games' progress (see **Save state**), or with the shared state
a module store holds for everything subscribed to it (see **Game-detail store**).

### Quick Access entry / entry marker / tab glyph

The **Quick Access entry** is Tender's own row in Steam's Quick Access tab strip — the glyph in the rail, the panel
behind it, and the **entry's heading** Steam draws above that panel from what the entry hands it. It is added by
patching the two renderers Steam draws the menu with and pushing an entry into the tab array they hand back, so it
composes with Decky Loader's entry rather than going through it, and it appears whether or not Decky is running.

The **entry marker** is the property the entry carries to say it is ours (`tender`), and it is what makes a render pass
over an array the entry is already in add nothing. **It is not the injection's marker** — that one
(`window.__tender_panel__`, → Injection) says a JS context already carries the panel, and the two are never called by
the same name.

The **tab glyph** is what the strip draws: the mark reduced to one tone with no disc, the sync ring levelled and
thickened for the size the strip draws it at, and the body as the button bars, solid and with nothing marking the four
button positions — at the size the glyph asks for a bar is too narrow to hold a second shape. It is generated from the
mark's own drawing routines (`scripts/logo/tabicon.py`) rather than drawn by hand, and nothing about it moves at rest —
the one state it reads is the update dot (→ Available release), whose only motion is one fade when its release is seen —
because the motion it shipped with cost roughly 29% of one core for as long as the menu was open (→
`docs/architecture/qam-panel.md`, The glyph).

_Avoid_: **tab** on its own for the entry, which is also Steam's word for the L1/R1 views inside a wide page (→ QAM
page); **plugin entry** and **Decky tab**, neither of which this is; **the tab's heading** and **the panel's heading**
for the entry's heading, which is one thing and takes one name.

### QAM page / Main / wide page

What Tender's Quick Access Menu panel shows at one time, chosen by the panel's router (`Page` in
`frontend/src/types/navigation.ts`). Exactly one page is mounted at a time; navigating to another unmounts it. **Main**
is the page the panel opens on: notices, status, the conditional slot, the download summary and the menu. A **wide
page** is a page that widens the panel from 348 px to 854 px for as long as it is mounted — the full screen width on the
Deck, whose Big Picture viewport is 854 CSS px across. The width belongs to the page, not to a view inside it, and it
collapses again when the page unmounts, the QAM tab changes or the panel closes. Every page is one or the other, and the
page table in `docs/architecture/qam-panel.md` is where each page's width is decided. _Avoid_: sub-page, screen, route
(a **route** is a Steam page outside the QAM, such as the game detail page).

### List and detail

The layout of a wide page whose entries each carry a detail: the list on the left, the focused entry's detail on the
right. **Focus selects** — moving through the list changes the detail at once; A operates the control in the row (a sync
toggle), never the selection. The two regions scroll independently. _Avoid_: master/detail, sidebar.

### Inventory row (Data Management)

A row on the **Data Management** page. It names a **population** — a set of things this device holds — and never an
operation; which populations the page carries is decided in `docs/architecture/qam-panel.md`, not here. The row states
that population's numbers and no verb: the verb lives on the button in the detail pane, which is what lets a row exist
that offers no action at all (recovery bundles are listed there and deleted nowhere). **Gone from RomM is a population
too** — the versions this device still keeps that the server no longer has — which is what lets it sit beside the others
instead of being an errand; removing them is still a **Prune** (→ Unbind / stale / prune), and that word names the
operation, never the row. A count that costs a server round trip or a backend scan is not fetched on arrival: the row
reads `scan` until the reader asks for it. _Avoid_, as a name for one of these rows: operation, action (an **action
token** is a different thing entirely), and **danger zone** — the narrow panel's name for the page, which described the
risk rather than the contents.

### Preview

The answer to "what would a sync change" — the delta the backend computes without applying it, holds for **30 minutes**,
and hands over as a `SyncPreview`: the library-wide counts, the per-platform split, the added and removed collection
names, and the id an apply names it by. It is a **held** thing, not a screen: the backend stages one snapshot at a time
and the frontend keeps whatever it was handed in a module store, so it outlives the panel that asked for it. A preview
ends exactly three ways the reader chooses, all of them on the Sync page — **applied**, **cancelled**, or **refreshed**
(discarded and replaced by a fresh one) — and it expires on its own if none of them happens. A fourth ending is the
page's own: a successful **Force Full Sync** discards the state the preview was worked out against, so the preview goes
with it, discarded on both sides exactly as Cancel discards one. An expired preview is still shown, so nothing the
reader was told disappears behind them; what goes is the offer to apply it. _Avoid_: dry run, plan (a **plan** is the
run's own work queue, one unit per platform or collection), diff.

### Conditional slot

The one row under Main's status rows that can be pressed, present only while the Sync page has something to report — a
run in flight, or a preview waiting to be answered — and absent otherwise. It states coarsely — a short label, and
beside it the run's step counter or the preview's counts, which can be a phrase carrying no number at all — and opens
the Sync page, exactly as the menu's Sync entry does. The status rows above it state and do nothing, and the slot is the
single exception; it is not the panel's only door besides the menu, but it and a notice's own button are there only
while their condition is, which is what leaves the menu the navigation that is always in the same place. _Avoid_: status
card, banner (a **notice** names a condition that needs the user; this states what the Sync page is doing), button.

### Notice / home

A **notice** is Main's standing statement of a condition that needs the user (settings were reset, a sync paused on the
session budget, an update was rolled back). They do not all sit at the top: some lead the panel above the status rows,
and others sit inside the status block, below the conditional slot. `docs/architecture/qam-panel.md`'s Main section has
which and the order. The **home** of a condition is the one page where it is acted on. A notice names the condition and
jumps to its home; the action exists only there, never on the notice. A condition answered **once and for all** — the
user picks between named outcomes, and answering ends the condition for good — has no page to return to, so its home is
a modal opened from the notice; that modal _is_ the home, not an exception to the rule. A condition with no home in the
panel stays a notice without a jump, with Dismiss where there is a sensible end to it. _Avoid_: banner (component names
only), warning, alert.

### Throbber

The spinning ring the panel shows at every wait, left of the label that says what is under way — the ring Play shows
while it checks saves. Which waits show it and which do not is `docs/architecture/qam-panel.md`'s, "Waiting". New code
and architecture prose say **throbber**, Steam's own name for it; older text and the user-facing docs say **spinner**,
which means the same ring. _Avoid_: loader.

### Available release / installed program

An **available release** is a Tender release a user could install: GitHub calls it latest, its tag is
`tender-v<version>`, its `romm-tender-<version>.tar.gz` is attached with a valid sha256 `digest`, and the
`romm-tender-<version>.tar.gz.sha256` file the installer verifies against is attached beside it. A release published
without those files yet — the assets job uploads them minutes later — is not available, and neither is one whose tarball
carries no valid digest or has no checksum file, since it could not be verified. The **update notice** on Main names
only an available release that is strictly newer than the running version and not the version the user dismissed. The
**installed program** is the process the installed service runs, the one an update can replace; a run from a checkout
checks and shows the notice like any other, and is never offered an install. `domain/update_release.py` answers which
process is the installed program; `services/update_check.py` keeps the last available release a check saw and decides
whether the notice shows. A release is **seen** once the user has had Settings › Updates open on it; seen is per
version, and it takes the dots that mark the way to the release and its toast, never the notice. _Avoid_: "new version"
for a release that is merely published; **seen** for what a check found — that is the stored release
(`update_check_last_seen` predates the term).

### Install attempt / wait reason

An **install attempt** is one press of Install under Settings › Updates, for the available release the last check
stored: from the press, through the download and its digest check, to the installer started as the transient unit
`romm-tender-update` — after which the installer stops this process — or to a failure (`download_failed`,
`checksum_mismatch`, `installer_not_started`, `installer_stopped`, `game_started`, `running_apps_unknown`,
`new_version_does_not_start`), which removes what it staged. From the press until it fails the attempt holds the
**update rule** (see **Conflict rules**). Nothing retries an attempt by itself; a failed attempt, or an update the
installer rolled back or refused, is offered again as **Try again**. The **attempt record** (`update-attempt.json`) is
the backend's own note of an attempt whose installer it started, which tells the next start whether that installer
stopped without updating; the installer never writes it. A **wait reason** is one thing a press has to wait for because
the restart would cut it short — a running app, a sync, a download, a cleanup, a migration that is moving files, the
reload limit, and **other work**: any other claim of work held on the **Prune conflicts**, where an endpoint that only
reads, or writes a cache it can build again, holds none that counts — and a running-apps reading or a reload-limit
reading that could not be taken is a wait reason of its own, never "nothing running" or "the limit lets one through". A
**paused** ROM download is not one: the restart cancels it, and the panel says so. `domain/update_install.py` names the
steps, failures and reasons; `services/update_install.py` runs the attempt. _Avoid_: "update" alone for the attempt — an
update is what the installer does, and it can be rolled back after the attempt has ended.

### Pre-install check

The **pre-install check** is the installer's try of the version it has just unpacked, before it stops or replaces
anything: the new version builds itself on copies of the user's data and starts nothing. A version it cannot build, or
that crashes it, is **refused**: the unpacked files are removed and nothing is changed. It runs on a first install as
well as on an update, and only an update's refusal is recorded (below). A check that does not finish, or cannot copy the
data it builds on, refuses nothing: it says nothing about the version, so nothing is changed and nothing is recorded. It
catches what stops a version being built, never what fails once it runs — answering the panel, loading it into Steam —
which the rollback still catches. A release from before the check has none and is installed without one. How it runs:
[Running an installed one](docs/contributing/development.md#running-an-installed-one). _Avoid_: **start-up check**,
which is the panel's own question about Steam's modules (above), and **pre-flight**, which is the installer's check of
the machine before any of this — a Python new enough, the user manager, a native Steam, no Tender plugin left in Decky
Loader, and no Tender backend running outside its unit.

### Rolled-back update / update announcement

A **rolled-back update** is an update whose new version did not answer, so the installer put the previous version and
its data back. Its record is the installer's `update-failure.json` in the state directory — the version it tried, the
version it went back to, and when — which the installer writes and removes and the backend only reads. The same file
records an update the **pre-install check** refused, marked `"kind": "check"`, where the version "gone back to" is the
one that was never replaced; a record without `kind` is a rollback, and a backend from before the check reads a refusal
as one. The record **stands** only while the running version is the one it went back to; one that outlived that is a
leftover and is shown nowhere. The **rolled-back notice** on Main states a standing record — a rollback, or a refusal by
the pre-install check, under the same name — until the user dismisses it or the next update that answers removes it, and
for that long the update notice does not name the version it tried. The **update announcement** is what a start on a
version that moved owes the panel — an update, or a return to an earlier release — told twice over: one toast, raised
once per process, and a card on Main that stands until dismissed. The backend compares the running version with the one
the previous start recorded (`last_run_version`), and a rollback is never announced. `domain/update_outcome.py` decides
which version is announced and which way it moved; `services/update_outcome.py` keeps the announcement for its process
and reads the record. _Avoid_: "failed update" for the record alone — an update can fail before anything is replaced,
and then nothing is rolled back; only a refusal by the pre-install check is recorded, and an install attempt that failed
before its installer ran is not. The exception is the installer's fixed filename, `update-failure.json`, and the code
names that follow it (`UpdateFailure`, `read_update_failure`, `dismiss_update_failure`, `UpdateFailureNotice`, the
answer's `failure` key): each of those means the installer's record — of a rolled-back update or of a refused one —
never an attempt that failed before its installer ran.

### Failed-update toast / installer output

The **failed-update toast** tells the user an update failed without the panel being open, once per failure: for a
standing record of the installer's and for an installer an earlier start found stopped, once across starts — the backend
keeps the stamp each was acknowledged for — and for an **install attempt** this backend runs, once for this process —
the backend holds it owed, per press, until the panel acknowledges it. A record whose card was dismissed owes none. The
**installer output** of a failed update is what its installer printed, read back from the journal for Settings ›
Updates: the one run of `romm-tender-update` that belongs to that failure — never merely the latest run — and, after a
rollback, what the failed version printed while it tried to start; every admission token in it is hidden.
`domain/update_output.py` decides what of a run is shown; `services/update_output.py` picks the run. _Avoid_: "log" for
the installer output — Tender's log is `backend.log`, which the installer does not write to.
