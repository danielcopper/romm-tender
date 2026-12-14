"""RetroDECK runtime folder, system, and core resolution Protocols.

Services query the host RetroDECK/RetroArch/ES-DE environment through
these Protocols: RetroDECK's folders (a system's ROM folder, the ROM, BIOS
and saves roots, the move code's roots), platform-to-system resolution,
where a game's save lives, and RetroArch core lookups for ES-DE configured
systems.
``PlatformCoreReader`` exposes Tender's own per-platform core
selection (stored in ``settings.json``, not the ES-DE gamelist) that the
resolver layers over the shipped default.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from collections.abc import Iterable

    from domain.emulator_pick import StoredPick
    from domain.emulator_sources import ArrangedSource, SourceReport, SourcesReading
    from domain.firmware_wants import FirmwareCatalogue, SourceCatalogues
    from domain.launchability import Launchability
    from domain.platform_system import PlatformKeys, PlatformSystem, SystemArgument
    from domain.retrodeck_folders import FolderRefused, MoveRoots
    from domain.rom_install import RomInstall
    from domain.save_answer import SaveAnswer
    from domain.savestate_location import NoSavestates, SavestateLocation
    from domain.source_roots import SourceRoots
    from domain.start_command import StartAnswer
    from domain.tender_folder import SourceRomFolders


class SourcePlatformSystems(Protocol):
    """Which system a platform is in one emulator source, asked of the resolver by the platform's slug and folder."""

    def platform_system(
        self,
        keys: PlatformKeys,
        *,
        platform_name: str,
        source: str | None = None,
        reading: SourcesReading | None = None,
    ) -> PlatformSystem:
        """The system in *source*, the answering source where it is ``None``."""
        ...

    def asked_or_why(
        self, *, source: str | None = None, reading: SourcesReading | None = None
    ) -> tuple[ArrangedSource | None, str | None]:
        """The source a question for *source* goes to, and — where there is none — why, from one reading.

        Why is in :mod:`domain.emulator_sources`' words: no source is detected,
        every detected one is switched off, or detection failed.
        """
        ...


class PlatformSystems(Protocol):
    """The system a RomM platform is in an emulator source, and the system an installed game is asked about.

    A platform's system reads its kept record and may read RomM's listing and ask
    the resolver, so no call is made while a Unit of Work is open or on the
    event loop. An install that records a system is asked about by it; one in
    the library records none (#2223 D39) and is asked about by its platform's.
    """

    def platform_system(
        self,
        keys: PlatformKeys,
        *,
        source: str | None = None,
        reading: SourcesReading | None = None,
        ask_romm: bool = True,
    ) -> PlatformSystem:
        """The system the platform *keys* names is in *source*, the answering source where it is ``None``.

        A download names the source it lands in; every other question asks the
        answering source. Where nothing is kept for the platform, RomM's listing
        is read and kept, unless *ask_romm* is false — a caller that must not
        reach the network then gets the name kept for the folder, else the
        folder or the slug as the name. A read that
        fails raises nothing: it answers ``UNASKED`` with the reason and message
        ``classify_error`` gives the failure and the source that would have been
        asked, and keeps nothing.
        """
        ...

    def rom_system(
        self, keys: PlatformKeys, install: RomInstall | None, *, reading: SourcesReading | None = None
    ) -> PlatformSystem:
        """The system a game is asked about: its install record's where that records one, else the platform's."""
        ...

    def installed_system(self, install: RomInstall, *, reading: SourcesReading | None = None) -> SystemArgument | None:
        """What a question about *install*'s game names its system by (``PlatformSystem.taken``); opens its own UoW."""
        ...

    def listed_platforms(self) -> frozenset[PlatformKeys] | None:
        """The slug and folder of every kept platform; ``None`` where no listing was ever kept. Reads nothing from RomM.

        Each platform RomM listed at the last sync, and every one kept since —
        a listing read for a platform with nothing kept keeps the whole listing.
        """
        ...

    def kept_folders(self, platform_slug: str) -> frozenset[str]:
        """The ``fs_slug`` of every kept platform of *platform_slug*. Reads nothing from RomM."""
        ...


class FirmwareResolver(Protocol):
    """Read what every installed libretro core wants, live off the machine.

    The whole-machine question, and it is the right one only where the caller
    has **no platform to name**: the RetroDECK-home migration's untracked-BIOS
    sweep. It enumerates installed cores, so it carries no standalone emulator
    at all and can never say what one wants — a platform-scoped answer asks
    :class:`FirmwarePlatformResolver` instead.

    Implementations never raise and never guess: a reading that fails comes back
    as a catalogue with no placements and ``resolved`` clear, which classifies
    every server file as ``unknown`` rather than as "nothing needed".
    """

    def __call__(self) -> FirmwareCatalogue: ...


class FirmwarePlatformResolver(Protocol):
    """Read what ONE system's emulators want, verified, live off the machine.

    Every platform-scoped firmware answer. *system* is the resolved RetroDECK
    system name (ADR-0010 §2), and the answer covers every emulator the
    frontend's catalogue offers for it — libretro and standalone alike, which is
    the whole reason this question exists beside :class:`FirmwareResolver`.

    **The reading is verified, and that is a contract rather than an
    implementation detail.** Two things cannot be answered without reading
    bytes: a packaged rule card that identifies its image by content names no
    file until one is read, and a folder declaration is satisfied by a file
    INSIDE the folder rather than by the folder being there. An unverified
    answer states both as silence, which a caller cannot tell from "nothing is
    wanted". The cost is bounded by the system's own scope rather than by the
    whole BIOS root.

    Implementations never raise and never guess, on the same terms as
    :class:`FirmwareResolver`.
    """

    def __call__(self, system: SystemArgument, /) -> FirmwareCatalogue:
        """*system*'s demand in the emulator source that answers for it."""
        ...

    def every_source(self, system: SystemArgument, /) -> SourceCatalogues:
        """*system*'s demand in each enabled source, in the user's order, and the sources that could not be read."""
        ...

    def source_roots(self) -> dict[str, SourceRoots | None]:
        """Every detected source's roots, switched on or off, by kind; ``None`` where they could not be asked."""
        ...


class FirmwareIdentityProvider(Protocol):
    """Ask what a piece of firmware content is, by its MD5 — the resolver's identification, a slow question per file.

    Answers every name the resolver knows the content under, empty where it
    does not know it, and ``None`` where nothing could be asked.
    """

    def __call__(self, md5: str) -> tuple[str, ...] | None: ...


class RetroDeckFolders(Protocol):
    """RetroDECK's folders, each the resolver's answer — or the refusal that stands in for one.

    The search for a game's copy already on the device, and its use or removal,
    ask :meth:`copy_folder`, which refuses unless RetroDECK is detected and
    switched on, the resolver did more than assume the root the folder lies in,
    the home RetroDECK's settings name is not missing, and the folder lies below
    a root that exists. A removal of a game's installed content is bounded by its
    system's own folder, which :meth:`rom_folders` answers for several systems
    at once; it refuses where :meth:`rom_root` cannot be named, in the words an
    uninstall says, and refuses one system alone where RetroDECK names no
    folder for it. :meth:`bios_folder` answers ``None`` only where RetroDECK
    is not detected, and :func:`no_bios_root`'s refusal where a detected
    RetroDECK names no BIOS folder; :meth:`saves_root` answers ``None`` for
    both. Every removal question refuses where the resolver only assumed its
    root, and none minds the switch. Where detecting the sources, or asking
    about RetroDECK's roots, raised, every question refuses — the copy's folder only
    once RetroDECK is not switched off, which it says first; a raise on a
    system's own folder refuses only that system's folder. A refusal comes
    back as a value; the caller that needed the folder raises it.
    :meth:`move_roots` is the move code's, ``None`` where RetroDECK is not
    detected. Every path is symlink-resolved.
    """

    def copy_folder(self, system: SystemArgument, /) -> str | FolderRefused: ...

    def rom_root(self) -> str | FolderRefused: ...

    def rom_folders(self, systems: Iterable[str]) -> dict[str, str | FolderRefused] | FolderRefused: ...

    def bios_folder(self) -> str | FolderRefused | None: ...

    def saves_root(self) -> str | FolderRefused | None: ...

    def move_roots(self) -> MoveRoots | FolderRefused | None: ...


class CoreInfoProvider(Protocol):
    """Emulator resolution for ES-DE configured systems, consumed by services.

    Exposes the read seam services need to answer, from the frontend's own
    emulator catalogue alone, "which emulator is the system-layer default for
    this system, and what else could it launch with?" without depending on the
    concrete adapter. Resolution is system-layer only; Tender's own
    per-platform and per-game selections are layered on top by
    ``active_emulator_for_rom``, not here.

    Every answer is asked live, through the answering emulator source
    (:class:`EmulatorSourcesReader`). *reading* is a run's one reading, handed
    down so a run that asks the same question for many games asks it once;
    without one, the call takes a fresh reading of its own.
    ``get_emulator_options`` asked with *content_path* answers for one game,
    whose own choice in ES-DE it then marks, and asked with *source* answers
    for that detected source instead of the answering one.

    ``get_active_core`` stays libretro-only — the first libretro command a
    system declares. It is carried and currently read by nothing in
    production: the firmware layer's BIOS filter used to key on it and now
    takes the platform's own pick, so the emulator a surface names and the core
    it judges by come off one choice. The full picker (``get_emulator_options``)
    is emulator-kind-aware (libretro OR standalone).

    ``launchability`` answers for one game's file and one entry, asked when
    that game's page or its emulator menu reads it or the game starts, never
    for a list of games.
    """

    def get_active_core(
        self, system: SystemArgument, /, *, reading: SourcesReading | None = None
    ) -> tuple[str | None, str | None]: ...

    def get_emulator_options(
        self,
        system: SystemArgument,
        /,
        *,
        reading: SourcesReading | None = None,
        content_path: str | None = None,
        source: str | None = None,
    ) -> dict[str, Any]: ...

    def sources_reading(self) -> SourcesReading:
        """A fresh reading of the emulator sources, for a call that asks every source in the user's order."""
        ...

    def launchability(
        self, system: SystemArgument, content_path: str, /, *, label: str, reading: SourcesReading | None = None
    ) -> Launchability: ...


class EmulatorSourcesReader(Protocol):
    """The emulator sources the resolver detects, arranged by the user's order and switches.

    ``read`` detects afresh and answers one :class:`domain.emulator_sources.SourcesReading`;
    a run that asks the same questions for many games takes one and hands it
    down. ``describe`` is what the settings list shows of every detected source:
    over the sources a given reading detected, arranged as the settings stand
    now, or from a fresh reading. ``rom_folders`` is what a place for Tender's
    folder is judged against.
    """

    def read(self) -> SourcesReading: ...

    def describe(self, reading: SourcesReading | None = None) -> tuple[SourceReport, ...]: ...

    def rom_folders(self) -> tuple[SourceRomFolders, ...] | None:
        """Every detected source's ROM folder and system folders, resolved; ``None`` where they could not be read."""
        ...


class SaveLocationReader(Protocol):
    """Where one ROM's save lives, what it consists of, and whether it may be synced.

    The read seam behind every save-file question Tender used to answer
    from its own per-system extension table. It is asked per ROM and per the
    emulator that would launch it, because a save location is a property of the
    emulator and not of the platform: the same PS2 game is two shared memory
    cards under standalone PCSX2 and could be a file per game under a libretro
    core.

    Implementations never raise and never guess. Every way the question cannot
    be put — no emulator resolved, no emulator source answering, a refused
    catalogue, the catalogue not offering the label, the entry declining, the
    reader failing — comes back as a :class:`domain.save_answer.SaveAnswer` in
    the ``unestablished`` state, which refuses the sync. The one thing an
    implementation may never do is answer "nothing to sync", which a caller
    reads as a green light.

    Every call is a live reading. A remembered granularity is the failure this
    seam exists to avoid: the user changes a core's options in the emulator's
    own quick menu between one launch and the next sync, and a stale answer
    would have Tender carry a shared card as though it were one game's.
    Within one sync operation the entry gate's reading is handed down rather
    than taken again — live is a property of operations, not of layers.

    ``resolve_savestate_location`` puts the savestate question to the same
    entry. Its ``None`` is the same honest "nothing could be established", kept
    apart from :class:`domain.savestate_location.NoSavestates`, which is the
    resolver stating that the emulator has none.

    ``installation_detected`` says whether an emulator source answers that has
    been set up, so a caller can tell "every answer refused" apart from "there
    was nothing to ask yet".

    The named methods are load-bearing: `scripts/check_uow_seam_nesting.py`
    matches this seam by them, where a call-shaped seam is matchable only by
    whatever attribute a consumer happens to bind it to.
    """

    def resolve_save_answer(
        self, *, system: SystemArgument, content_path: str, emulator_label: str | None, content_installed: bool
    ) -> SaveAnswer: ...

    def resolve_savestate_location(
        self, *, system: SystemArgument, content_path: str, emulator_label: str | None
    ) -> SavestateLocation | NoSavestates | None: ...

    def installation_detected(self) -> bool: ...


class SystemM3uSupportFn(Protocol):
    """Return whether ES-DE lists ``.m3u`` as a supported extension for a system.

    Backed by ES-DE's own per-system ``<extension>`` list in ``es_systems.xml``
    — the same file ES-DE consults to decide directory-collapse — so a service
    can gate ``.m3u`` generation and launch-file selection on whether the
    platform's emulator can actually read a playlist. Default-safe: ``False``
    for an unknown system or when ``es_systems.xml`` cannot be found.
    """

    def __call__(self, system: SystemArgument, /) -> bool: ...


class SystemSupportedExtensionsFn(Protocol):
    """Return the extensions ES-DE accepts for a system, verbatim (a frozenset).

    Backed by the same per-system ``<extension>`` list in ``es_systems.xml`` as
    :class:`SystemM3uSupportFn`, so a service can intersect the live accept-list
    with the disc-image set and never offer a disc the emulator cannot launch.
    The tokens are ES-DE's own, both cases where the file lists both.
    Default-safe: an empty frozenset for an unknown system or when
    ``es_systems.xml`` cannot be found (every caller treats the empty answer as
    "cannot tell" and falls back to its permissive branch, never to a refusal).
    *reading* is a run's one reading of the emulator sources, as on
    :class:`CoreInfoProvider`; without one the call takes a fresh reading.
    """

    def __call__(self, system: SystemArgument, /, *, reading: SourcesReading | None = None) -> frozenset[str]: ...


class InstalledSystemFn(Protocol):
    """What a question about an installed game names its system by: ``PlatformSystems.installed_system``.

    Opens its own Unit of Work and may ask the resolver, so it is called from a
    worker thread outside any.
    """

    def __call__(self, install: RomInstall, /, *, reading: SourcesReading | None = None) -> SystemArgument | None: ...


class SystemKnownFn(Protocol):
    """Whether the frontend's catalogue holds a system at all, as the resolver resolves it.

    ``True`` when it holds it, ``False`` when the catalogue was read and holds
    no such system, and ``None`` when the catalogue could not be read or the
    system resolved to several of its systems, which is a different thing from
    a denial and must not be treated as one.

    The candidate search asks before it searches a system's directory: a
    directory that is not an ES-DE system is not a place a game can live, so a
    namesake inside it is content the emulator will never look at. The same
    answer also protects the accept-list's default-safe branch, which reads an
    empty extension set as "cannot tell" and would otherwise let every entry
    through for a directory that was never a system.
    """

    def __call__(self, system: SystemArgument, /) -> bool | None: ...


class StartCommandReader(Protocol):
    """How one game starts with one entry, as the resolver's launch command states it (#2221 D1, D2).

    The composition root satisfies this with ``AtlasLaunchAdapter``.
    ``start_command`` is asked about a launch verdict: it asks the answering
    source with the system, the verdict's ``start_path`` and its entry's
    label, and answers a complete command as Tender runs it — the folders in
    *writable* and *read_only* granted to a Flatpak start — or why the
    resolver gives no complete command.
    """

    def start_command(
        self,
        system: SystemArgument,
        launch: Launchability,
        /,
        *,
        writable: tuple[str, ...] = (),
        read_only: tuple[str, ...] = (),
        reading: SourcesReading | None = None,
    ) -> StartAnswer: ...


class PlatformCoreReader(Protocol):
    """Read seam for Tender's own per-platform core selection.

    Exposes the ``settings.json`` ``platform_cores`` map (a platform's
    ``fs_slug`` → the stored pick) so the resolver can layer a user-chosen
    platform-wide core over the default without reading the retired ES-DE
    gamelist. Returns the pick stored under a key — its label and the kind of
    the source it was chosen from — or ``None`` when nothing is stored there,
    or no key is given. Which keys a game's pick is read under is
    :func:`~domain.emulator_pick.game_platform_pick`.
    """

    def get_platform_core(self, platform_folder: str | None) -> StoredPick | None: ...
