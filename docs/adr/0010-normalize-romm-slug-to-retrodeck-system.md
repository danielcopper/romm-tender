---
status: accepted
decided: 2026-06-05
updated: 2026-12-22
---

# Platform identity is normalized to a RetroDECK `system` at the RomM seam; local resolution keys by `system`, never by the raw RomM slug

## Scope

Implemented incrementally: the save-extension keying lands with this ADR
([#899](https://github.com/danielcopper/decky-romm-sync/issues/899)); the core / firmware / game-detail normalization is
a follow-up (the slug→system leak issue). The full multi-vocabulary reference table under `docs/architecture/` is
completed after the naming research (ES-DE / RetroArch / standalone-emulator naming for
[#129](https://github.com/danielcopper/decky-romm-sync/issues/129)).

## Context

The plugin ingests games from RomM and then resolves, **locally**, where each game's saves live, which file extensions
to probe for them, which emulator core launches the game, and which BIOS it needs. Every one of those is a decision
about the **local RetroDECK / RetroArch environment**, not about RomM.

A platform is named by **different vocabularies at different layers**, and they do not always agree:

| Vocabulary                       | Example (Dreamcast / NGP)         | Source                                                       | Used for                                          |
| -------------------------------- | --------------------------------- | ------------------------------------------------------------ | ------------------------------------------------- |
| RomM `slug`                      | `dc` / `neo-geo-pocket`           | RomM API (canonical)                                         | **input only** — must be normalized               |
| RomM `fs_slug`                   | `dc`                              | RomM library scanner (igir `{romm}` token produces it)       | RomM's on-disk folder name                        |
| RomM `igdb_slug`                 | `dreamcast`                       | RomM metadata                                                | BIOS (`known_bios_files.json`)                    |
| RetroDECK / ES-DE `system`       | `dreamcast` / `ngp`               | `platform_map` value, `es_systems.xml`, `core_defaults.json` | **all local decisions** (saves, cores, gamelists) |
| RetroArch `corename` / `core_so` | `Flycast` / `flycast_libretro.so` | core `.info` / `.so`                                         | active core, sort-by-core save subdirs            |
| BIOS-folder slug                 | `pcsx2/bios` → `ps2`              | RetroArch cores                                              | BIOS placement (its own space)                    |

RomM holds `slug`, `fs_slug` and `igdb_slug` as **independent** fields that may diverge, and RomM **changed its slug
scheme over versions** (PR #1674 / migration 0046 standardized short "Universal Platform Slugs" — `dreamcast → dc`,
`playstation → psx` — while other platforms keep long IGDB-style slugs such as `neo-geo-pocket`, `pokemon-mini`,
`commodore-cdtv`) yet still accepts the old folder names for its scanner. So **`slug == system` cannot be assumed**.

The plugin already normalizes RomM `slug` / `fs_slug` → RetroDECK `system` in exactly one place: `resolve_system`
(`adapters/romm/http.py`) backed by `platform_map` (`defaults/config.json`), at download time. The resolved `system` is
stored on the install (`rom_installs.system`) alongside the raw `platform_slug`.

The bug that surfaced this (during #899): `get_save_extensions` was keyed by the **raw RomM `platform_slug`**, while the
save **directory** in the very same function (`resolve_save_dir`) was keyed by the normalized `system`. Because
`slug != system` for many platforms (`dc != dreamcast`), the override silently missed and core-specific saves (`.bkr`,
`.dsv`, …) were never probed → silent save loss. The **same raw-slug leak** exists in core / firmware / game-detail
resolution: the system-keyed seam in `es_de_config.py` (parameters literally named `system_name`) is fed the raw slug,
so e.g. a core override is written to `ES-DE/gamelists/dc/` while RetroDECK's launcher reads
`ES-DE/gamelists/dreamcast/` — the core choice is silently lost.

## Decision

1. **RomM's platform identity (`slug` / `fs_slug`) is input only.** It is normalized to a RetroDECK `system` **exactly
   once**, at the RomM seam (`resolve_system` / `platform_map`); the resolved `system` is the identity carried
   downstream and stored on the install.
2. **Every local decision keys by the normalized `system`** — save directory, save extension, core selection, gamelist /
   `<altemulator>` writes — **never** by the raw RomM slug. Where a value is genuinely **core-specific**, it keys by the
   **active core on top of `system`** (see §5 of the save-sync-coverage doc), not by the platform alone.
3. **The save-extension override map (`_PLATFORM_OVERRIDES`) is keyed by `system`.** Keys are RetroDECK system names,
   not RomM slugs. (Implemented in #899.)
4. **BIOS / firmware resolution is a separate vocabulary** (the RomM / BIOS-folder slug space — `known_bios_files.json`
   IGDB slugs, folder overrides like `pcsx2/bios → ps2`) and is **deliberately NOT** normalized to `system`. Those
   lookups are correct in their own slug space; normalizing them to `system` would break BIOS resolution. When a service
   does both a core lookup (system space) and a BIOS lookup (BIOS space) on the same slug, only the core lookup is
   normalized.
5. **`resolve_system` keeps its verbatim fallback** (unknown slug → returned as-is); it is **not** changed to
   normalize-or-fail. An unmapped / new platform must still launch with default behavior. Robustness is therefore
   bounded by `platform_map` coverage, which is maintained as a standing concern (map-coverage audit follow-up).

## Consequences

- Save-extension lookup is now consistent with the save directory and **robust to RomM slug variants**: short and long
  forms collapse to one `system` through `platform_map` (`ngp ← {ngp, neo-geo-pocket}`,
  `saturn ← {saturn, sega-saturn}`, …). Lands in #899.
- Override keys that no RomM slug can ever resolve to (`saturnjp`, `amiga1200`, `amiga600`, `cdtv`) are **unreachable**
  under system-keying and were dropped: a JP-Saturn / Amiga-600/1200 ROM resolves to `saturn` / `amiga` and is covered
  by those keys; `cdtv` needs a `platform_map` entry first (`commodore-cdtv → cdtv`) before its `.nvr` override can
  return — deferred to the map-coverage audit.
- The **same decision must be applied to core / firmware / game-detail resolution** (the live slug→system leak). Done as
  a separate follow-up: inject a `SystemResolver`, normalize the raw slug before the system-keyed seams
  (`get_active_core` / `get_available_cores` / `set_*_override`), and **leave the BIOS-folder lookups untouched**.
  Uninstalled ROMs (game-detail) have no `installed.system`, so those services call
  `resolve_system(rom.platform_slug, …)` themselves.
- A `system` value not present in `platform_map` (e.g. `commodore-cdtv` today) degrades to the same safe default as
  before (no regression) but cannot reach a system-keyed override until mapped.
- The vocabulary boundaries above become the **foundation for multi-emulator support** (#129): each standalone emulator
  carries its own save-path / naming convention, layered on top of `system` + active core. The full reference table
  (including the ES-DE / RetroArch / standalone specifics still being researched) lives under `docs/architecture/`.

## Alternatives considered

- **Keep keying by the raw RomM slug; add long-form aliases to the override map.** Rejected: incomplete (which aliases,
  per platform, unbounded as RomM evolves) and it duplicates the normalization `platform_map` already performs.
  System-keying reuses the single existing seam.
- **Normalize everything, including BIOS lookups, to `system`.** Rejected: BIOS resolution is correct in the RomM /
  BIOS-folder slug space; normalizing it to `system` would break it. The vocabularies are genuinely distinct and must
  not be conflated — a blanket `platform_slug → system` rename in `firmware.py` is a bug, not a fix.
- **Make `resolve_system` fail on an unknown slug (normalize-or-die).** Rejected: an unmapped / new platform must still
  launch with default behavior; failing would break it. Verbatim fallback plus active map-coverage maintenance is the
  safer posture.

See also: [ADR-0003](0003-json-sqlite-persistence-boundary.md) (persistence boundary),
[ADR-0008](0008-rom-install-launch-file-and-rom-dir.md) (`RomInstall` fields incl. `system`),
[#129](https://github.com/danielcopper/decky-romm-sync/issues/129) (multi-emulator seam).

## Amendment — the system is the emulator source's answer, and an unknown platform has none

Recorded for [#1806](https://github.com/danielcopper/romm-tender/issues/1806). `platform_map` and §5's verbatim fallback
are gone. A platform's `system` is the emulator source's own answer, asked through the vendored resolver
(`systems_for_platform`) with the ids RomM holds for the platform — IGDB, libretro, ScreenScraper, TheGamesDB, in that
order — and it is asked of each source for itself: a download, and every question about where one would land, of
RetroDECK, every other question of the answering source. Where no id gives a switched-on system, the platform has **no
system**, not its raw slug: nothing is downloaded, and the platform's pages say so. The raw slug named a folder no
catalogue declares, so ES-DE never scanned what landed there; the robustness §5 bought was that folder. An installed
game keeps the `system` its install record holds. §1 changes its place: RomM's identity is still input only, but what it
is turned into a `system` with is its ids rather than `slug` / `fs_slug`, through `PlatformSystems` rather than
`resolve_system` / `platform_map`, and once per source asked rather than once at the RomM seam; the `system` an install
records is still the one carried downstream. §2–§4 stand: the resolved `system` is still the identity every local
resolution keys by, and the BIOS-folder vocabulary is still kept apart from it. How the answer is chosen is
[core-emulator-selection.md](../architecture/core-emulator-selection.md#a-platforms-system)'s.

## Amendment — the platform is asked with RomM's slug and folder, and the answer's system is forwarded as it names it

Recorded for [#2751](https://github.com/danielcopper/romm-tender/issues/2751)
([#2217](https://github.com/danielcopper/romm-tender/issues/2217) D16–D18,
[#2225](https://github.com/danielcopper/romm-tender/issues/2225) D8). The first amendment's ids are no longer what a
platform is asked with: the resolver's platform question is asked with exactly two (source, key) pairs, RomM's slug
(`("romm", slug)`) and the platform's folder in RomM (`("folder", fs_slug)`), the same for every question and every
source, and the resolver's own platform table translates them; RomM's ids are kept and not sent. The answer names a
system as a `(source, key)` pair, and Tender forwards that pair to every later question rather than holding or comparing
a system name of its own; an installed game is asked by the name its install record holds, as §2 keeps it. Where the
pairs leave several switched-on systems, Tender picks none — the first amendment's choice among several (named like the
platform, else the first listed) is withdrawn — asks every later question with the pairs, and links nothing. A platform
with no system names which of five cases holds: the resolver cannot match it, RomM's slug and folder name different
systems, the source's frontend has none, it has one this machine has not set up, or only a switched-off one. §2–§4
stand. Not taken: sending the ids where several systems remain — measured on 37 RomM platforms with emu-atlas 0.35.0,
they narrowed one, and RomM's libretro name for it contradicted the other pairs.

## Amendment — of several systems, a download takes the one 0.33.1 used

Recorded for [#2938](https://github.com/danielcopper/romm-tender/issues/2938) (D1,
[#2225](https://github.com/danielcopper/romm-tender/issues/2225) D8, changed 2026-12-22). The second amendment left a
download of a platform with several switched-on systems nowhere to land: it goes into RetroDECK's ROM folder, where each
system has a folder of its own, so every such download was refused — on RetroDECK 0.10.10b the Wii, the Sega CD and the
Master System among them, platforms Tender 0.33.1 downloaded. So 0.33.1's rule for RomM's slug is back for this one
question: the system `platform_map` gave the slug, else the slug itself, by §5's fallback — `mastersystem` for `sms`,
`daphne` for `daphne`. `domain/platform_system.py::_SYSTEM_0_33_1_NAMED_OTHERWISE` holds only what the slug does not
say: the slugs RomM gives today that `platform_map` gave another name, of the platforms several systems can remain for.
Left out are slugs RomM has since renamed (`sega-cd`) and 0.33.1's look at the folder where the slug had no entry; both
need a slug the resolver does not know, and such a download stays refused. The rule chooses among the systems the answer
names and adds none: the chosen system is forwarded as the answer named it, and where 0.33.1's system is not among them
the download is refused as before.

It answers one question, which folder a download lands in, and with it where the game page and the search for a copy
already on disk look, since a copy beside the download would otherwise go unseen. The emulator list, the BIOS answer and
its links and an uninstalled game's save answer are still asked with the pairs or not at all, so the rule never decides
what a platform is. An installed game is asked by the name its install record holds, as §2 keeps it.

The rule goes once downloads land in Tender's own library
([#2737](https://github.com/danielcopper/romm-tender/issues/2737)), where no system's folder has to be chosen. Until
then the table takes no name 0.33.1 did not use: a platform whose 0.33.1 system is not among the remaining ones stays
refused, as `z-machine` would on RetroDECK's unreleased 0.11.0 branch, which has no system of that name. Not taken: the
first amendment's choice among several (named like the platform, else the first listed), which picks a system for
platforms no earlier download settled; and keeping the refusal until the library download, which takes away downloads
0.33.1 made.
