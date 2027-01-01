"""Multi-method cross-service Protocols.

When one service needs a small handful of methods from another, the
caller depends on a narrowly-typed Protocol instead of the concrete
service class. This keeps the ``services/`` layer independent (no
service-to-service concrete imports) while still letting one service
delegate a chunk of behavior to another. Each Protocol here is the
narrow seam one consuming service sees of another service's surface.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping, Sequence
    from contextlib import AbstractAsyncContextManager

    from domain.artwork_slot import ArtworkSlot
    from domain.disc_selection import Disc
    from domain.emulator_choice import ResolvedEmulator
    from domain.emulator_commands import EmulatorOption, LaunchingEmulator
    from domain.emulator_sources import SourcesReading
    from domain.platform_system import PlatformKeys
    from domain.refusal import DomainRefused
    from domain.rom_install import InstallOrigin, RemovalBounds, RomInstall
    from domain.start_command import PreparedStart
    from domain.update_release import LatestRelease
    from lib.errors import Refused
    from lib.partial_failure import PartialFailure
    from models.prune import InstalledContentRemoval, PruneSaveBackup, SourceClaim
    from models.shortcut_artwork import SlotAnswer, WrittenIcon
    from models.state import ShortcutRegistryEntry


class ListingRefiler(Protocol):
    """Moves Tender's older per-platform entries to the platforms a read of RomM's listing names.

    Every reader that keeps or uses RomM's platform listing hands what it read
    here, so the download records, the per-platform picks and the per-platform
    sync toggles follow the user's current RomM (#2452 D6, D7, D8). ``do_refile``
    is blocking and never raises: a failed move is reported by the refiling
    itself, and the reader goes on with the entries where they were — except
    toggles whose move was saved in vain, which stay moved (D23).
    """

    def do_refile(self, platforms: Sequence[Mapping[str, Any]]) -> None: ...

    def listed_folders(self) -> frozenset[str] | None:
        """The ``fs_slug`` of every platform the last listing handed here names; ``None`` before the first."""
        ...


class ListingKeeper(Protocol):
    """Keeps every platform a read of RomM's listing names, in place of those kept before for the slugs it names.

    The refiling hands each listing it is given here, so a game with no
    ``fs_slug`` recorded can find the one platform kept for its slug
    (#2452 D15). Blocking.
    """

    def keep_listing(self, platforms: Sequence[Mapping[str, Any]]) -> None: ...


class ListingReplacer(Protocol):
    """Keeps exactly the platforms a sync's read of RomM's listing names, in place of every one kept before.

    The library sync hands its listing here, so a platform RomM no longer
    lists is no longer kept. A failed write is logged by the platform system
    and leaves the run alone. Blocking.
    """

    def replace_listing(self, platforms: Sequence[Mapping[str, Any]]) -> None: ...


class ListingKeeperProvider(Protocol):
    """Deferred access to the :class:`ListingKeeper`, consumed by the refiling.

    The platform system hands its own listing reads to the refiling, so it is
    built after it; the composition root binds it once both exist and hands
    the refiling this getter (a ``LateBinding``).
    """

    def __call__(self) -> ListingKeeper: ...


class PlatformPicksWriter(Protocol):
    """The one writer of the per-platform emulator picks, consumed by the refiling and the core service.

    *build* is handed the picks as they stand, under the lock every change of
    them is made under, and answers the whole new map, or ``None`` to change
    nothing. The new map is saved; where the save raises, the old one is put
    back and the exception propagates. Answers whether a map was built. Blocking.
    """

    def replace(self, build: Callable[[Mapping[str, Any]], dict[str, Any] | None]) -> bool: ...


class PlatformSwitchesWriter(Protocol):
    """The one writer of the per-platform sync toggles, consumed by the library fetcher and the refiling.

    Both methods run *build* under the lock every change of the toggles is made
    under and save the map it answers; where the save raises, the exception
    propagates. Blocking.
    """

    def replace(self, build: Callable[[Mapping[str, Any]], dict[str, Any]]) -> None:
        """Put *build*'s map of the current toggles in their place; a failed save puts the old map back."""
        ...

    def carry_over(self, build: Callable[[Mapping[str, Any], Mapping[str, Any]], dict[str, Any] | None]) -> bool:
        """Put the toggles *build* moves from those kept by RomM id, and the current ones, in place of both.

        *build* answers ``None`` to change nothing yet. Answers whether a map was
        built; ``False`` too where nothing is kept by id. A failed save keeps the
        moved map.
        """
        ...


class RomInstallRecorder(Protocol):
    """The one writer of a ``rom_installs`` row.

    Both a completed download and an adoption reach an install through here, so
    the row an adoption writes is derived by exactly the rules a download's is —
    ``file_path``, ``rom_dir`` and ``system`` — rather than by a second
    implementation free to drift from it (ADR-0028).

    Synchronous: it opens a short write Unit of Work, so
    callers on the event loop offload via ``loop.run_in_executor``.
    """

    def do_record_install(
        self,
        *,
        rom_id: int,
        rom_detail: dict[str, Any],
        file_path: str,
        rom_dir: str | None,
        system: str,
        origin: InstallOrigin,
        cleanup: Callable[[], None],
    ) -> tuple[str | None, str | None]:
        """Persist the install, returning ``(file_path, None)`` or ``(None, error)``.

        *cleanup* removes the just-placed artifact when the RomM data fails the
        aggregate's invariant and nothing is persisted.
        """
        ...


class SiblingSupersedeFn(Protocol):
    """Strip any other installed version of this ROM's sibling group (#1298).

    One downloaded version per shortcut binding, whichever route produced it —
    an adopted install is an install (ADR-0028), so adoption is held to the rule
    the download path already enforces. Returns once the group is clean or every
    removal succeeded, and raises the removal's refusal otherwise, which the
    caller must let abort it: a half-applied supersede leaves two installed
    versions, the state the rule exists to prevent.

    Which siblings qualify is deliberately **not** part of this contract — the
    "bound to the same shortcut or unbound, never one bound to another
    shortcut" rule has one implementation behind this seam. What is: an
    adoption passes the path it is about to record as *adopted_path*, and a
    sibling whose install is recorded there hands its record over and keeps its
    files, because those files are the content being adopted.
    """

    async def __call__(self, rom_id: int, *, adopted_path: str | None = None) -> None: ...


class SiblingSupersedeProvider(Protocol):
    """Deferred read of :class:`SiblingSupersedeFn`.

    The supersede lives on DownloadService, which is constructed *after*
    RomAdoptionService (it consumes the adoption service's occupancy gate), so
    the composition root binds this after both exist.
    """

    def __call__(self) -> SiblingSupersedeFn: ...


class DownloadTargetGateFn(Protocol):
    """Decide whether a download may write the content it has computed a path for.

    Returns ``None`` when nothing is in the way — the path is free and no file
    elsewhere in the platform folder looks like this game, what is there is this
    ROM's own install, or the user chose to replace what they were shown and it
    has been cleared. Otherwise it raises one of these refusals:

    - ``target_occupied``, carrying both sides of the comparison;
    - one of the three the candidate search raises: ``adoption_candidates``,
      ``unusable_namesake`` or ``candidate_vanished``;
    - ``invalid_candidate``, for a *candidate_path* outside this game's
      platform folder;
    - RetroDECK's folder refusal (``FolderRefused``), where this system's ROM
      folder may not be used;
    - ``unsafe_replace_target``, for content to replace outside that folder;
    - ``rename_collisions``, for names a discarded candidate's saves would take
      that *collision_choice* does not answer;
    - ``replace_failed`` or ``rename_failed``, for a carry of those saves that
      stopped before it renamed or set aside anything;
    - ``replace_failed``, for a removal the replace could not complete with no
      save carried before it.

    Where that carry, or the removal after it, stopped with files already
    renamed or set aside, it returns the partial failure naming them instead.
    No transfer starts unless it returns ``None``.

    *candidate_path* names the entry the user was shown when it sat elsewhere in
    the folder under another name; with *replace* it is removed and its saves
    carried to the canonical name, which is what the dialog's second
    confirmation promises. *collision_choice* answers the collision that carry
    can raise. *resume* suppresses the candidate search: a resume continues a
    decision already taken, and the file the user declined must not refuse the
    transfer they started.

    *folder_path* is the second path a download claims when the ROM is served
    in both shapes (``domain/served_shape.py``) — a single zip that may be
    unpacked claims the file it arrives as at *checked_path* and the folder it
    would become here — and ``None`` otherwise. *confirmed_paths* lists each
    path whose dialog the user answered with replace. Which occupied paths
    *replace* covers — and so which are refused with ``TargetOccupied`` instead —
    is ``replace_covers``'s (``domain/served_shape.py``).

    *page_saw_candidate* is not an answer but a report — what the game page told
    the user before they pressed. The search's last check is a backstop over it,
    which is what makes the button's promise keepable: the page and the search
    read the same folder from different knowledge and have diverged four times,
    so nothing rests on them agreeing (ADR-0028).

    Awaitable: describing an occupied directory walks it whole, clearing one
    deletes it whole, and the candidate search lists a directory and reads
    archive indexes, so the implementation runs that work off the event loop.
    The caller just awaits an answer.
    """

    async def __call__(
        self,
        rom_detail: dict[str, Any],
        checked_path: str,
        *,
        replace: bool,
        resume: bool = False,
        candidate_path: str | None = None,
        collision_choice: str | None = None,
        page_saw_candidate: bool = False,
        folder_path: str | None = None,
        confirmed_paths: list[str] | None = None,
    ) -> PartialFailure | None: ...


class AdoptionCandidateProbeFn(Protocol):
    """Cheap "is this game already here under another name" answer for the game detail read.

    The composition root satisfies this with
    ``RomAdoptionService.has_adoption_candidate`` — the same service as the gate
    above, running the same ``matching_entries`` filter over the same folder
    (read leaner here: names and kinds, no size or mtime).

    The two answer from **different knowledge** and are not held to agreeing.
    The page has a ``roms`` row and must stay network-free and instant; the gate
    has the server payload and the path the download derived. That difference has
    produced a real divergence four times — the shape RomM serves, the platform
    directory, the name matched, and the directory listing itself — so the
    button's promise does not rest on an invariant over the two searches. It
    rests on the gate's last check: whatever this returned, a press ends in an
    answer, because a page that reported a copy and a search that can say nothing
    specific produce ``candidate_vanished`` rather than a silent download.

    It answers the page's question only — a boolean, enough to label the button —
    and stops at the name match, skipping the archive reads that rank candidates
    for the dialog. Never raises: every failure answers ``False``, because a
    search that could not run must not make a game look uninstallable.

    A UoW-opening seam — it reads the install rows to subtract content another
    game already owns — so the caller resolves it outside any open Unit of Work.
    """

    def __call__(self, keys: PlatformKeys, fs_name: str) -> bool: ...


class RetryStrategy(Protocol):
    """HTTP retry wrapper pair consumed by SaveService and PlaytimeService.

    ``with_retry`` promises that *fn* is called at least once and that a
    transient failure may be retried — not a fixed attempt count. Two things
    shrink the ladder, both invisible from the call site:

    - **Nesting collapses.** The implementation runs one ladder per call stack,
      so wrapping a callee that already retries internally adds no attempts and
      no backoff; the outermost wrap is the only ladder. Wrap at the level whose
      failure you want retried as a unit — a wrap around a paginating or
      multi-request callee re-runs the whole unit, which is usually the point.
    - **A server known unreachable costs one attempt with no backoff**, and a
      ladder already sleeping gives up as soon as another caller discovers the
      server is down. The call still really goes out every time, so nothing has
      to reset that state for the next attempt to succeed.
    """

    def is_retryable(self, exc: Exception) -> bool: ...

    def with_retry(self, fn: Any, *args: Any, max_attempts: int = 3, base_delay: int = 1, **kwargs: Any) -> Any: ...


class BiosChecker(Protocol):
    """BIOS status checking consumed by GameDetailService.

    One entry point, and it is live. There is deliberately no cheap cached twin:
    a BIOS answer may not outlive the page that asked for it, so a page that
    wants one asks for it, and a page that has not asked yet shows that it does
    not know.

    ``launching_emulator`` is pre-resolved rather than a ROM filename: the
    per-game emulator is resolved upstream (GameDetailService runs
    ``ActiveCoreReader.resolve_rom`` where it already holds the ``rom_id``) so
    the BIOS filter never re-derives it. It is the whole PICK
    rather than one field of it: the answer states both the emulator it was
    filtered by and the name it prints, so the two travel as one value and no
    caller can pair one emulator's identity with another's name
    (``domain.emulator_commands.LaunchingEmulator``). Its identity names a
    standalone emulator as readily as a libretro core. ``None``, passed when
    nothing could be resolved for the ROM, means "use the platform's own pick".

    ``rom_regions`` are the game's own regions as RomM names them, so a one-of
    group is judged for the regions this game is sold in rather than for every
    region the group serves.

    ``install`` is the game's install record, whose system an installed game
    is asked about; ``None`` asks the platform's system in the answering
    source.

    ``platform_folder`` is the folder RomM keeps the game's platform in, by
    which the emulator pick is found and whose firmware store the answer reads;
    ``platform_slug`` is the slug by which the system is found.
    """

    async def check_platform_bios(
        self,
        platform_slug: str,
        platform_folder: str,
        launching_emulator: LaunchingEmulator | None,
        rom_regions: tuple[str, ...],
        install: RomInstall | None,
    ) -> dict[str, Any]: ...


class ActiveCoreReader(Protocol):
    """Per-ROM active-core resolution consumed by the read-path core consumers.

    The composition root satisfies this with ``ActiveCoreResolver``.
    ``active_emulator_for_rom`` names the entry a ROM starts with — a libretro
    core or a **standalone** emulator (PCSX2, RPCS3, …) — and is what a consumer
    asks by default. ``active_core_for_rom``
    is its ``.so``-space projection for the two save-sync reads keyed off the
    libretro core (core-change detection and the upload's emulator tag):
    ``(None, None)`` / ``(None, label)`` means no libretro core (unconfigured, or a
    standalone emulator) and they degrade. Both draw from the same resolution, so
    no read diverges from the start. ``resolve_rom`` answers the choice behind
    both — the entry, the layer it came from and a stored pick passed over
    because its label is gone — for a surface that says what stands in the
    game's way. ``reading`` is a run's one reading
    of the emulator sources, handed down by a run that resolves many ROMs; a
    caller without one leaves it out and the call asks fresh.
    """

    def active_core_for_rom(self, rom_id: int) -> tuple[str | None, str | None]: ...

    def active_emulator_for_rom(
        self, rom_id: int, *, reading: SourcesReading | None = None
    ) -> EmulatorOption | None: ...

    def resolve_rom(self, rom_id: int, *, reading: SourcesReading | None = None) -> ResolvedEmulator | None: ...


class DiscResolver(Protocol):
    """Per-ROM multi-disc launch-path resolution.

    The composition root satisfies this with ``DiscLaunchResolver``. The start
    check, the questions a game's page asks about its start and the disc-picker
    use cases ask "which path is this installed ROM's launch verdict asked
    with, given its persisted disc pick?" and operate entirely in path space.
    :meth:`enumerate_discs` lists the launchable discs in disc order (empty for a
    single-file ROM); :meth:`resolve_disc_path` resolves the pin over that list;
    :meth:`resolve_for_install` is the convenience that does both. A
    non-multi-disc ROM resolves to its own ``file_path`` unchanged; a stale pin
    degrades to the default with a WARNING rather than raising. ``reading`` is a run's
    one reading of the emulator sources, handed down so the accept-list a
    folder-backed ROM is enumerated against is asked once per system per run.
    """

    def enumerate_discs(self, install: RomInstall, *, reading: SourcesReading | None = None) -> list[Disc]: ...

    def resolve_disc_path(self, install: RomInstall, discs: list[Disc], selected_disc: str | None) -> str: ...

    def resolve_for_install(
        self, install: RomInstall, selected_disc: str | None, *, reading: SourcesReading | None = None
    ) -> str: ...


class SaveDriftProbeFn(Protocol):
    """Local-save check consumed by VersionSwitchService and PruneService.

    The composition root satisfies this with ``SaveService.check_local_drift``.
    It reads the ROM's save files against their recorded syncs without asking
    the server, after following a moved save directory under the ROM's
    ``rom_lock``. Its ``stranding`` field
    (``domain/save_stranding.py::stranding_verdict``) says whether a change to
    the ROM's shortcut would strand saves that exist nowhere else: a version
    switch moving it off a downloaded version, or a removed-game cleanup
    removing the whole game. Returns
    ``{"rom_id", "drifted", "only_here", "stranding"}`` and never raises.
    """

    async def __call__(self, rom_id: int) -> dict[str, Any]: ...


class ReachabilityProbeFn(Protocol):
    """Server-reachability probe consumed by VersionSwitchService.

    The composition root satisfies this with ``ConnectionService.probe_reachability``.
    Fires a single-attempt, short-timeout heartbeat and returns ``{"online": bool}``
    — the version-switch save-stranding refusal reports it as ``server_reachable``
    so the frontend offers "Sync now & switch" only when a sync could actually
    run. Never raises (an offline verdict is ``online: False``).
    """

    async def __call__(self) -> dict[str, Any]: ...


class InstalledRomRemoverFn(Protocol):
    """Installed-ROM removal consumed by DownloadService (sibling supersede, #1298).

    The composition root satisfies this with ``RomRemovalService.remove_rom_unchecked``:
    the removal runs inside a download or an adoption that has answered for its
    own conflict rules, so it checks none of the ``remove_rom`` endpoint's.
    Before downloading a version whose sibling group already has another version
    on disk, DownloadService strips that install through this seam — reusing the
    canonical file-deletion + ``rom_installs`` cleanup rather than duplicating it.
    Returns the removal's success answer and raises its refusal.
    """

    async def __call__(self, rom_id: int) -> dict[str, Any]: ...


class InstalledRomFilesRemoverFn(Protocol):
    """Filesystem-only installed-ROM removal consumed by explicit prune.

    Answers what the removal came to and never raises a refusal: a ROM with
    nothing installed is a removal that changed nothing, and one that raised is
    ambiguous, because it may have deleted files before it stopped.
    """

    def __call__(self, rom_id: int, claims: dict[str, SourceClaim] | None = None) -> InstalledContentRemoval: ...


class SaveDirectoriesRecorderFn(Protocol):
    """Recording the installed ROMs' answered save directories afresh, consumed by MigrationService.

    The composition root satisfies this with ``SaveService.rerecord_save_directories``.
    The RetroDECK home migration calls it once the files are moved: it owns the new
    location, and a record left naming the old home would have the next path that
    touches that game's saves follow a copy the user chose to leave there back over
    the one they kept. Each record is
    replaced by today's answer, or dropped where that answer is one the follow does
    not act on.
    """

    async def __call__(self) -> None: ...


class SaveDirectoriesRecorderProvider(Protocol):
    """Deferred access to :class:`SaveDirectoriesRecorderFn`, consumed by MigrationService.

    MigrationService is built before SaveService, which is handed its migration
    gate, so the composition root binds the recorder once both exist and hands
    MigrationService this getter (a ``LateBinding``).
    """

    def __call__(self) -> SaveDirectoriesRecorderFn: ...


class ActiveDownloadRomIdsFn(Protocol):
    """Active-download rom-id snapshot consumed by VersionSwitchService (#1298 F1).

    The composition root satisfies this with ``DownloadService.active_download_rom_ids``.
    A version switch is refused while any member of the target's sibling group has
    an active download — the user is asked to cancel it first. Returns a snapshot
    of the rom ids with an in-flight or queued transfer; a *paused* download is not
    in the set (its task's ``finally`` already released the claim), so a switch is
    allowed while a sibling is paused and a stale resume is refused downstream in
    ``resume_download`` instead. Never raises.
    """

    def __call__(self) -> set[int]: ...


class RunningRomIdsFn(Protocol):
    """The ROMs whose shortcut Steam lists as running, consumed by the save services and the removed-game cleanup.

    The composition root satisfies this with ``RunningGames.running_rom_ids``.
    Each call is one fresh reading of ``SteamInterfaceReader.running_apps``,
    matched to ROMs by ``roms.shortcut_app_id``; what counts as running is
    ``docs/architecture/save-file-sync-architecture.md``'s, "Is the game
    running". Where no reading could be taken, the answer is ``None``, never
    an empty set, which is a reading that lists none of Tender's games; what
    each reader does then is that page's too. Never raises.
    """

    async def __call__(self) -> frozenset[int] | None: ...


class PruneSaveCoordinator(Protocol):
    """Exact-path save inventory, locking, and backup consumed by prune.

    ``back_up_prune_saves`` answers what the backup came to and never
    raises a refusal: one that raised is ambiguous, because it may have moved a
    save before it stopped.
    """

    def lock_prune_roms(self, rom_ids: list[int]) -> AbstractAsyncContextManager[None]: ...
    def inventory_prune_saves(self, purge_rom_ids: list[int]) -> dict[str, Any]: ...
    def back_up_prune_saves(
        self, files: list[dict[str, str]], claims: dict[str, SourceClaim] | None = None
    ) -> PruneSaveBackup: ...
    def validate_prune_absences(self, claims: dict[str, SourceClaim]) -> bool: ...


class AchievementsReader(Protocol):
    """Achievement data access consumed by GameDetailService."""

    def get_ra_username(self) -> str: ...

    def get_progress_cache_entry(self, rom_id_str: str) -> dict[str, Any] | None: ...


class ArtworkManager(Protocol):
    """Artwork operations consumed by LibraryService."""

    async def download_artwork(
        self,
        all_roms: list[dict[str, Any]],
        emit_progress: Any,
        is_cancelling: Any,
        progress_step: int = 4,
        progress_total_steps: int = 6,
        label: str = "",
        applied_sources: dict[int, str] | None = None,
    ) -> dict[Any, Any]: ...

    async def refresh_changed_covers(
        self,
        all_roms: list[dict[str, Any]],
        registry: dict[str, dict[str, Any]],
        emit_progress: Any,
        is_cancelling: Any,
        progress_step: int = 4,
        progress_total_steps: int = 6,
        label: str = "",
    ) -> list[dict[str, int]]: ...

    async def count_cover_refreshes(
        self, all_roms: list[dict[str, Any]], registry: dict[str, dict[str, Any]]
    ) -> int: ...

    def finalize_cover_path(self, grid: str | None, cover_path: str, app_id: int, rom_id_str: str) -> str: ...

    def remove_artwork_files(self, grid: str, rom_id: str | int, entry: ShortcutRegistryEntry) -> None: ...


class CoverSlotReader(Protocol):
    """The cover slot as the game page's ARTWORK tab needs it from the cover's owner.

    Implemented by ``ArtworkService``, which owns the RomM cover, its cache and
    its grid copy; consumed by ``SteamGridService`` for the cover's row and for
    setting the cover back to automatic.
    """

    def is_cover_set_in_steam(self, rom_id: int, app_id: int) -> bool:
        """Whether *app_id*'s cover in Steam's grid directory is not Tender's cover for *rom_id* (sync, reads files)."""
        ...

    async def refresh_cover_unchecked(self, rom_id: int) -> dict[str, Any]:
        """Reload *rom_id*'s RomM cover into the cache and the grid copy, without the caller's conflict rules.

        Refuses as ``ArtworkService.refresh_cover`` does.
        """
        ...


class ArtworkRemover(Protocol):
    """Delete the on-disk artwork files associated with a registry entry.

    Consumed by ``ShortcutRemovalService`` to clean up grid/banner/cover
    files when a shortcut is removed. The exact set of files and the
    naming scheme are an artwork-layer concern — this Protocol exposes
    the single-entry deletion seam the removal flow needs, and the grid
    images of one appId alone, for a shortcut whose ROM keeps its cover
    cache because its game keeps another shortcut.
    """

    def remove_artwork_files(self, grid: str, rom_id: str | int, entry: ShortcutRegistryEntry) -> None: ...

    def remove_grid_images(self, grid: str, app_id: int | str) -> None: ...


class SessionPlaytimeRecorder(Protocol):
    """Playtime end-of-session record consumed by SessionLifecycleService.

    The composition root satisfies this with ``PlaytimeService``'s
    ``record_session_end``, which returns the success answer and raises
    its refusal. The lifecycle service forwards the ``total_seconds``
    field to the frontend so the playtime display can be updated.
    Device-suspend time is excluded by the recorder itself via the
    monotonic clock (#1148); the caller passes no suspend duration.
    """

    async def record_session_end(self, rom_id: int) -> dict[str, Any]: ...


class SessionPostExitSync(Protocol):
    """Post-exit save sync consumed by SessionLifecycleService.

    The composition root satisfies this with ``SaveService``.
    ``post_exit_sync``'s returned shape carries ``success`` / ``synced`` /
    ``uploaded`` / ``downloaded`` / ``conflicts`` / ``message``. A refusal is
    raised as ``Refused``, with an ``offline`` detail when the server could
    not be reached, and a RomM error propagates. ``syncs_after_exit`` answers
    whether the settings let a game's exit be followed by a sync.
    """

    async def post_exit_sync(self, rom_id: int) -> dict[str, Any]: ...

    def syncs_after_exit(self) -> bool: ...


class SessionAchievementSync(Protocol):
    """Post-session achievement refresh consumed by SessionLifecycleService.

    The composition root satisfies this with ``AchievementsService``'s
    ``sync_achievements_after_session``. The lifecycle service kicks
    this off as a background task and logs what it raises; the frontend
    never observes the outcome.
    """

    async def sync_achievements_after_session(self, rom_id: int) -> None: ...


class SessionMigrationReader(Protocol):
    """Migration-state refresh + pending check consumed by SessionLifecycleService and StartRequestsService.

    The composition root satisfies this with ``MigrationService``'s
    ``refresh_state`` and ``is_retrodeck_migration_pending``. The
    refresh result is repacked into the typed DTO the frontend feeds
    into its migration stores; the pending check matches the safety
    net the migration rule provides for the endpoints that carry it,
    gating the destructive post-exit save sync from inside the lifecycle
    orchestration, and a start no panel holds from inside the answer to it.
    """

    async def refresh_state(self) -> object: ...

    def is_retrodeck_migration_pending(self) -> bool: ...


class ShortcutStarts(Protocol):
    """Prepares the start a launcher asks for, consumed by StartRequestsService.

    The composition root satisfies this with ``GameStartService``, whose
    ``prepare_shortcut_start`` says what it raises.
    """

    async def knows_shortcut(self, app_id: int) -> bool: ...

    async def prepare_shortcut_start(
        self, app_id: int, hand_over: Callable[[PreparedStart], Awaitable[None]]
    ) -> None: ...


class StartSourceReader(Protocol):
    """The launch check's read of the source that would start a game.

    The composition root satisfies this with ``EmulatorSourcesService``, whose
    method says what it answers and raises.
    """

    async def check_start_source(self) -> dict[str, Any]: ...


class SaveBackupFn(Protocol):
    """The sanctioned save-file backup funnel, consumed by AdoptionRenamer.

    The composition root satisfies this with ``SaveBackup.back_up_save_file`` —
    the single source of truth for the backup discipline, so a save is never
    destroyed without a recoverable copy (#965).
    An adoption's Overwrite answers for save and savestate files the user chose
    to lose, and those go through here rather than through a delete of their own:
    a second implementation of the discipline is how the first one stops being
    the discipline.

    ``saves_dir`` is the directory the file sits in and ``filename`` its name;
    the backup lands in ``<saves_dir>/.romm-backup/``, where the newest *keep*
    backups of the file are kept. Returns ``True`` when a file was moved,
    ``False`` when there was nothing there. Raises when the backup directory is
    unsafe or the move fails — the caller reports that rather than proceeding.
    """

    def __call__(self, saves_dir: str, filename: str, *, keep: int) -> bool: ...


class MigrationPendingFn(Protocol):
    """Pending-RetroDECK-migration check consumed by SaveService.

    The composition root satisfies this with
    ``MigrationService.is_retrodeck_migration_pending``. SaveService
    gates destructive operations on this signal.
    """

    def __call__(self) -> bool: ...


class LastSeenReleaseReader(Protocol):
    """The release check's own answer, read by the install: the last available release it saw.

    The composition root satisfies this with ``UpdateCheckService``, the one
    owner of the stored check. ``last_seen_release`` reads what the last check
    stored and asks nothing new; ``None`` where no check has seen an available
    release.
    """

    async def last_seen_release(self) -> LatestRelease | None: ...


class WorkInFlightFn(Protocol):
    """Whether one kind of work a restart would cut short is under way now.

    The composition root satisfies each with the reader on the service that
    owns the work. Answered from memory, so it may be asked on the loop.
    """

    def __call__(self) -> bool: ...


class HeldClaimsFn(Protocol):
    """The name of every claim on the prune conflicts held now — each operation's endpoint, each lease's key.

    The composition root satisfies this with ``PruneConflicts.held_claims``,
    which sweeps expired leases first. Answered from memory, so it may be
    asked on the loop.
    """

    def __call__(self) -> tuple[str, ...]: ...


class FailedInstallerStartFn(Protocol):
    """When the installer of the latest attempt was started, where that attempt failed after its installer ran.

    ISO-8601 UTC text to the second, or ``None`` where no such attempt is the
    latest. The composition root satisfies this with
    ``UpdateInstallService.failed_installer_started_at``. Answered from
    memory, so it may be asked on the loop.
    """

    def __call__(self) -> str | None: ...


class FailureToastAcknowledgeFn(Protocol):
    """Record that the panel raised the toast for the installer's record stamped *rolled_back_at*, for good.

    Answers ``{"success": True}``, and raises ``Refused`` for a stamp that is
    not a non-empty string. The composition root satisfies this with
    ``UpdateOutcomeService.acknowledge_update_failure_toast``.
    """

    async def __call__(self, rolled_back_at: object) -> dict[str, Any]: ...


class DownloadQueueFn(Protocol):
    """The ROM download queue as the panel is shown it: ``{"downloads": [entry, ...]}``, each with a ``status``."""

    def __call__(self) -> dict[str, Any]: ...


class UpdateInProgressFn(Protocol):
    """Whether an update of this program is being installed, consumed where a migration is checked outside the rules.

    The composition root satisfies this with
    ``UpdateInstallService.is_update_in_progress``. It is the update rule's
    answer, for the paths that ask the migration directly rather than through
    ``ConflictRules`` — the save engine's backstops and the post-exit sync.
    """

    def __call__(self) -> bool: ...


class DeviceIdProvider(Protocol):
    """Server device-id read consumed by PlaytimeService.

    The composition root satisfies this with ``SaveService.get_device_id``
    (which delegates to the ``DeviceRegistry``, the single owner of
    ``kv_config["device_id"]``). PlaytimeService reads the id to attribute
    native play-session ingests and to gate the offline outbox: a ``None``
    return means this device is not registered yet, so the session is folded
    locally and never enqueued (never wire an empty device id).
    """

    def get_device_id(self) -> str | None: ...


class DeviceForgetFn(Protocol):
    """Server-device-id reset consumed by ConnectionService.

    The composition root satisfies this with ``SaveService.forget_device``.
    ConnectionService invokes it on a successful sign-in whose origin differs
    from the previous token's origin: the registered device id is bound to the
    origin it was minted against, so a server switch must drop it (negotiate
    hard-404s a foreign device id), and the sign-in then registers this device
    against the new server (``DeviceRegisterFn``).
    """

    def __call__(self) -> None: ...


class DeviceRegisterFn(Protocol):
    """Device registration consumed by ConnectionService.

    The composition root satisfies this with
    ``SaveService.ensure_device_registered``. ConnectionService awaits it after
    every successful sign-in, whether save sync is on or off, so the device id
    the play-session upload and the save operations send exists from the
    sign-in on; whatever it raises is the sign-in's to log, never to fail on.
    """

    async def __call__(self) -> dict[str, Any]: ...


class PlaytimeScopeNoticeClearFn(Protocol):
    """Playtime read-scope re-sign-in notice reset consumed by ConnectionService.

    The composition root satisfies this with ``PlaytimeService.clear_scope_notice``.
    ConnectionService invokes it on a successful sign-in: the freshly minted token
    carries the ``roms.user.read`` scope (#1280), so any durable "sign in again to
    enable cross-device playtime" notice a prior 403 raised is now stale and must
    be cleared. Best-effort + local-only — a clear failure never fails the sign-in.
    """

    def __call__(self) -> None: ...


class ShortcutArtworkSource(Protocol):
    """What the shortcut artwork job asks of the SteamGridDB service: a wide grid, logo or icon, and an icon's write."""

    def icon_generation(self, app_id: int) -> int:
        """How many icons the game page has saved for *app_id* in this process."""
        ...

    async def write_job_icon(self, app_id: int, rom_id: int, generation: int) -> WrittenIcon | None:
        """Write *rom_id*'s cached icon, downscaled, for *app_id*, unless the game page saved one since *generation*.

        Answers what was written; ``None`` when the page saved an icon since,
        when the cache holds no icon for the ROM, or on a failure, which is
        logged and never raised: the downscale cannot read the icon (it then
        leaves the cache), the cache, the cached file or the database cannot
        be read, or the icon cannot be written.
        """
        ...

    def do_fetch_slot_artwork(self, rom_id: int, slot: ArtworkSlot) -> SlotAnswer:
        """Put SteamGridDB's image for *rom_id*'s wide grid, logo or icon into the artwork cache; say what came of it.

        Downloads only what the cache does not hold, by the one rule the game
        page uses. ``READY`` once the cache holds it; ``NONE``, recorded, when
        SteamGridDB has no candidate or does not know the game, or the ROM has
        no SteamGridDB id stored (no request then); a 429 ``RATE_LIMITED``; a
        401 or 403, or a stored key no HTTP header can carry, ``KEY_REFUSED``;
        anything else ``FAILED``, unrecorded.
        Synchronous — callers on the loop offload it.
        """
        ...


class RendererAboveCeilingFn(Protocol):
    """Whether Steam's renderer memory stands at or above the session budget's ceiling, by a GC-settled reading.

    The composition root satisfies this with ``LibraryService.renderer_above_ceiling``,
    which asks the sync's own ``SessionBudgetMonitor``. ``False`` when the
    reading cannot be taken.
    """

    async def __call__(self) -> bool: ...


class RendererAboveCeilingProvider(Protocol):
    """Late-bound :class:`RendererAboveCeilingFn` getter consumed by the shortcut artwork job.

    The job is built before the library service it reads through, so bootstrap
    hands it this getter (a ``LateBinding``). Each call returns the live
    :class:`RendererAboveCeilingFn`.
    """

    def __call__(self) -> RendererAboveCeilingFn: ...


class ShortcutArtworkJob(Protocol):
    """What a sync, a removed-game cleanup and a shortcut removal ask of the shortcut artwork job."""

    def request_run(self, *, settle: bool = False) -> None:
        """Run the job, or run it again once the run under way ends; *settle* waits for Steam's file to catch up."""
        ...

    async def stop_for_cleanup(self) -> None:
        """Stop the job, start no run until :meth:`resume_after_cleanup`, and wait for a write or hand-over under way.

        A cleanup calls it before it reserves its start, so nothing the job
        writes into the grid directory or hands over lands once it has. A fetch
        in flight is abandoned, though its thread runs on and may still fill the
        artwork cache or record that SteamGridDB has no icon, wide grid or logo
        for it.
        """
        ...

    def resume_after_cleanup(self) -> None:
        """Undo one :meth:`stop_for_cleanup`; once every one is undone, run the job.

        Each cleanup start that stopped the job calls it once: the start itself
        when it begins no run, or else the end of the run it began.
        """
        ...

    async def stop_for_removal(self) -> None:
        """Stop the run under way and wait for a write or hand-over under way.

        Its caller already holds a claim that every later run yields to by
        itself.
        """
        ...

    async def placeholder_path(self) -> str | None:
        """The placeholder icon's path, written if missing.

        ``None`` without a SteamGridDB API key, since no icon would replace it,
        and where it cannot be written.
        """
        ...


class IconPlaceholderPathFn(Protocol):
    """The placeholder icon a sync gives each shortcut it mints; ``None`` where there is none to give."""

    async def __call__(self) -> str | None: ...


class TenderFolderRecordReader(Protocol):
    """What one store has recorded under Tender's folders — the question each store answers for itself.

    A record is something the store keeps a path of, in the folder Tender
    gave it: a download, a firmware file, a save. A recovery bundle is not
    one. ``recorded_folders`` answers every Tender folder the store holds a
    record under, as the folder path it was given; ``forget_records_under``
    forgets every record under *folder* and deletes no file — the firmware
    store also removes its links into a file it forgets, except one under a
    root the resolver only assumed or whose source's roots could not be
    asked, which stays with its record forgotten. Both are called
    from a worker thread, and ``recorded_folders`` also from the event loop,
    by the folder rule (GLOSSARY.md → Conflict rules), so it answers from one
    short query.
    """

    def recorded_folders(self) -> frozenset[str]: ...

    def forget_records_under(self, folder: str) -> None: ...


class ForgetDownloadsUnderFn(Protocol):
    """Forgets every download recorded under one Tender folder, as forgetting a download does; deletes no file.

    Takes no removal claim. Called from a worker thread: the download-queue
    entries are dropped on the event loop, which owns the queue.
    """

    def __call__(self, folder: str) -> None: ...


class ForgetDownloadsUnderProvider(Protocol):
    """Deferred read of :class:`ForgetDownloadsUnderFn`.

    It lives on RomRemovalService, which is built after Tender's folder: its
    install bounds ask Tender's folder, whose stores include the install
    records this is handed to — so the composition root binds it after both
    exist.
    """

    def __call__(self) -> ForgetDownloadsUnderFn: ...


class TenderFolderRecordsRefusalFn(Protocol):
    """Why a change to what is recorded under one Tender folder waits — a ``folder_unreachable`` refusal — or ``None``.

    Looks at the folder, so it is called from a worker thread.
    """

    def __call__(self, folder: str) -> Refused | None: ...


class TenderFolderNotCurrentRefusalFn(Protocol):
    """Why a change to what is recorded under one Tender folder waits because the settings name another, or ``None``.

    Resolves both folders' paths, so it is called from a worker thread.
    """

    def __call__(self, folder: str) -> Refused | None: ...


class TenderFolderNotCurrentRefusalProvider(Protocol):
    """Deferred read of a :class:`TenderFolderNotCurrentRefusalFn`, consumed by the firmware store.

    Tender's folder asks the firmware store what is recorded under it, so the
    store is built first; the composition root binds this once the folder
    service exists.
    """

    def __call__(self) -> TenderFolderNotCurrentRefusalFn: ...


class InstallBoundReader(Protocol):
    """Where an install's content may be removed, and what holds a change to an install back.

    Both look at folders, and ``bounds`` also reads the database in its own
    Unit of Work, so they are called from a worker thread outside any.
    """

    def refusal(self, install: RomInstall) -> Refused | None: ...

    def bounds(self, installs: Sequence[RomInstall]) -> RemovalBounds[Refused | DomainRefused]: ...


class PrepareTenderFolderFn(Protocol):
    """Tender's folder made ready for one write, created where it is missing; refuses ``folder_unreachable``."""

    def __call__(self) -> str: ...
