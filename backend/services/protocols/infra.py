"""Cross-cutting infrastructure callable Protocols.

Narrow callable seams that don't belong to a specific I/O surface or
external system: frontend event emission, debug logging, generic
filesystem existence probes, the prune conflicts as the prune
service sees them, the conflict rules a use case checks at its entry, and the
small cross-service read/cleanup hooks (LibraryService pending-sync map,
download queue cleanup) that would otherwise require service-to-service
concrete imports.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal, Protocol

if TYPE_CHECKING:
    import asyncio
    from collections.abc import Awaitable, Callable, Mapping, Sequence
    from contextlib import AbstractAsyncContextManager

    from domain.controller_focus import FocusedWindow, RunningSteam, XDisplay
    from domain.sync_action import SyncAction
    from domain.update_output import JournalEntry


class EventEmitter(Protocol):
    """Emit a named event carrying one payload to the frontend; answers whether anybody heard it."""

    async def __call__(self, event: str, payload: object, /) -> bool: ...


class PanelConnectedFn(Protocol):
    """Is a panel connected to hear an event right now? The host's answer, handed in by the entry point."""

    def __call__(self) -> bool: ...


class PanelStarts(Protocol):
    """Whether the panel holds Steam's starts of Tender's shortcuts, as the panel says it (#2936 D1).

    ``note_held`` takes the word for the connection of the call it is made in,
    so it is called inside an endpoint's own call and nowhere else; ``held``
    answers whether the panel connected now gave it. The host's, handed in by
    the entry point.
    """

    def note_held(self) -> None: ...

    def held(self) -> bool: ...


class ResolveUploadConflictFn(Protocol):
    """Decide the fallback when an upload POST is rejected by RomM's 409.

    Given the four hashes that describe an upload race — the current local
    content hash, the baseline recorded at the last sync, the server's live
    content hash, and the server hash stored at the last sync — returns
    ``"download"`` when the local is provably safe to discard (unchanged
    since baseline, or byte-identical to the server head) and ``"conflict"``
    otherwise. ``None`` and ``""`` both read as "unknown" and never yield
    ``"download"``.

    Backed by the compiled gavel core (``adapters.gavel_native``) — the only
    implementation there is, in production and in tests alike.
    """

    def __call__(
        self,
        local_hash: str | None,
        last_sync_hash: str | None,
        server_content_hash: str | None,
        last_sync_server_hash: str | None,
    ) -> Literal["download", "conflict"]: ...


class ComputeSyncActionFn(Protocol):
    """Decide what to do with one ``(rom, filename, slot)`` triple.

    Given the local file's measurements (``None`` when it does not exist), the
    slot's server saves as the caller already filtered them, the recorded
    per-file sync state, this device's id, and the local content hash, returns
    the ``SyncAction`` to carry out — ``Skip`` / ``Upload`` / ``Download`` /
    ``Conflict``, with ``Download`` and ``Conflict`` naming the chosen save from
    the very list that was passed in.

    Backed by the compiled gavel core
    (``adapters.gavel_native.GavelNativeAdapter.compute_sync_action``) — the only
    implementation there is, in production and in tests alike.
    """

    def __call__(
        self,
        local_file: dict[str, Any] | None,
        server_saves_in_slot: list[dict[str, Any]],
        files_state: dict[str, Any],
        device_id: str,
        local_hash: str | None,
    ) -> SyncAction: ...


class DebugLogger(Protocol):
    """Log a debug/trace message string."""

    def __call__(self, msg: str) -> None: ...


class HostnameReader(Protocol):
    """Local device hostname source.

    Services consume this Protocol instead of ``socket.gethostname``
    directly so device registration stays free of raw syscalls and tests
    can pin the hostname without monkey-patching :mod:`socket`.
    """

    def get(self) -> str:
        """Return the local device hostname."""
        ...


class MachineIdReader(Protocol):
    """Stable machine-derived device identity source.

    Supplies the per-machine identifier device registration sends to RomM
    as the fingerprint ``hostname`` so the server dedupes this device
    across local-state wipes and reinstalls. Services consume this
    Protocol instead of reading the identity file directly so device
    registration stays free of raw I/O and tests can pin the value
    without touching the filesystem. ``None`` signals the identity is
    unreadable — callers degrade to no-fingerprint registration rather
    than substituting a colliding value.
    """

    def get(self) -> str | None:
        """Return the stable machine id, or ``None`` when unreadable."""
        ...


class PathExistsReader(Protocol):
    """Generic filesystem existence probe.

    Used by services that need to check whether a path is currently
    present on disk without touching ``os.path`` directly. Distinct from
    the domain-shaped ``CoverArtFileStore`` / ``DownloadFileStore`` /
    ``MigrationFileStore`` Protocols: this one exposes only the
    semantic question "does this path exist?" and carries no implication
    about which subtree of the filesystem the caller is reasoning about.
    """

    def exists(self, path: str) -> bool:
        """Return True when *path* refers to an existing file or directory."""
        ...


class ResolvedPathFn(Protocol):
    """The single spelling of one path — every symlink in it resolved.

    Used where a service compares paths recorded at different times that can
    spell one directory two ways: a root reached through a symlink (``/home`` is
    a link to ``/var/home`` on image-based distributions) answers to both names,
    and a string comparison reads that as two different directories (#1838).

    Both sides of such a comparison go through here, so a consumer's cost scales
    with the rows it checks and not with the values it checks them against.
    """

    def __call__(self, path: str) -> str: ...


class RendererRssFn(Protocol):
    """Current RSS of the Steam ``SharedJSContext`` renderer, in KB.

    The session-budget gate consults this to decide whether the next apply
    chunk would cross Steam's per-session heap budget. Returns ``None`` when the
    renderer's RSS cannot be read (no ``steamwebhelper`` process, unreadable
    ``/proc``) — the gate treats ``None`` as "measurement unavailable" and skips,
    so a broken reading never blocks a sync (fail-open).
    """

    def __call__(self) -> int | None: ...


class RendererGcFn(Protocol):
    """Force a garbage collection in the Steam renderer, returning success.

    Fired before an RSS reading so the measurement reflects settled heap rather
    than transient garbage (Steam's natural GC is measured-unreliable). Drives
    the CEF debugger over CDP. Returns ``False`` on any failure and never raises
    — a failed GC only means the subsequent reading is less precise, never that
    the sync should stop.
    """

    def __call__(self) -> bool: ...


class ListedRunningApp(Protocol):
    """One app Steam lists that holds a wait: its name, its app id, and whether its display status was read.

    ``status_read`` is false for an app that counts only because its status
    could not be read, which is never the same as one whose status was read
    and holds the wait. ``app_id`` is the id Steam lists the app under, and
    ``None`` where Steam's entry carried none.
    """

    @property
    def name(self) -> str: ...

    @property
    def status_read(self) -> bool: ...

    @property
    def app_id(self) -> int | None: ...


class SteamInterfaceReader(Protocol):
    """What only the process hosting this backend can read of Steam's interface.

    ``running_apps`` is one reading of the apps Steam lists whose display
    status holds a wait — Launching, Running or Terminating, or a status that
    could not be read — and ``None`` where no reading could be taken — no
    debugger attached, or the panel not being loaded at all — which is never
    the same as none running.
    ``reload_frees_at`` is the epoch second the limit on taking the interface
    down lets one more through, ``None`` while it would now.
    """

    async def running_apps(self) -> tuple[ListedRunningApp, ...] | None: ...

    async def reload_frees_at(self) -> float | None: ...


class TransientUnitControl(Protocol):
    """Starts a command as a transient systemd user unit, and asks whether it still runs.

    ``start`` answers ``None`` once the unit is started, or why it was not —
    a name still in use among them — and never waits for the command to end;
    it raises ``TimeoutError`` where no answer came, since the unit may have
    started all the same. ``is_active`` answers ``True`` while the unit runs,
    ``False`` once it has ended or is unknown, and ``None`` where no answer
    says either — the user manager could not be asked, or named another state.
    """

    def start(self, unit: str, command: Sequence[str], environment: Sequence[tuple[str, str]]) -> str | None: ...

    def is_active(self, unit: str) -> bool | None: ...


class JournalEntriesFn(Protocol):
    """Read entries of this user's systemd journal, oldest first.

    *unit* narrows them to one unit's, ``None`` reads every unit's; *since*
    and *until* bound them in epoch seconds, both ends included, and *last*
    keeps only that many of the newest. Raises ``OSError`` where the journal
    could not be read, a reader that gave no answer in time among them — an
    empty answer is always a journal that holds no such entry.
    """

    def __call__(
        self,
        unit: str | None,
        *,
        since: float | None = None,
        until: float | None = None,
        last: int | None = None,
    ) -> tuple[JournalEntry, ...]: ...


class GameProcessControl(Protocol):
    """Discovery and signalled termination of the processes a Steam shortcut started.

    The seam the stop-game ladder acts through: locate the processes running
    one shortcut, ask one process to exit, ask whether it has, and force it
    when it has not. POSIX signal numbers and ``/proc`` stay behind this
    Protocol — a service reasons in pids, ``request_stop`` / ``force_kill`` /
    ``is_alive``, never in ``SIGTERM`` / ``SIGKILL`` — so the escalation policy
    stays expressible without raw syscalls in ``services/``.
    """

    def find_game_processes(self, app_id: int) -> list[int]:
        """Return the processes Steam started for shortcut *app_id*, deepest first.

        Only that shortcut's own process tree: another game running at the
        same time, in the same emulator or another, is a tree of its own and
        never reported here. The emulator is reached before the shell wrappers
        that would otherwise tear it down mid-write, and the sandbox's own
        processes are excluded: every reported pid is a legitimate signal
        target. An empty list means the shortcut is not running (or the process
        table is unreadable, which is indistinguishable from here; both mean
        "nothing to stop").
        """
        ...

    def request_stop(self, pid: int) -> bool:
        """Ask *pid* to exit cleanly. Returns True when the request was delivered.

        Exactly one such request is ever sent per process — see the ladder in
        ``services.game_process`` for why a retry is forbidden. False means the
        request never landed (the process had already exited, or it is not ours
        to signal), so the caller carries that pid no further.
        """
        ...

    def force_kill(self, pid: int) -> bool:
        """Terminate *pid* unconditionally. Returns True when the kill was delivered.

        The ladder's last rung, reached only once the grace window expires with
        the process still alive. False means the pid was already gone or is not
        ours to signal.
        """
        ...

    def is_alive(self, pid: int) -> bool:
        """Return True while *pid* is still a live process.

        A process that has exited but not yet been reaped (a zombie) is **not**
        alive: it has already run its exit path, so reporting it alive would
        spend the whole grace window and provoke a pointless force kill.
        """
        ...


class SteamLaunchReader(Protocol):
    """Which Steam launch a process runs under.

    ``launched_app_id`` walks from *pid* up its parents to the ``reaper`` Steam
    started a launch under, and answers that launch's app id — any game's, not
    only a shortcut's — or ``None`` where the process runs under none.
    """

    def launched_app_id(self, pid: int) -> int | None: ...


class RunningSteamReader(Protocol):
    """One reading of the Steam this user runs; ``None`` where none runs or it could not be read."""

    def read(self) -> RunningSteam | None: ...


class FocusedWindowReader(Protocol):
    """One connection to the desktop session's X server, as the focus watcher uses it.

    ``connect`` opens it — closing any connection open before — and answers
    ``None``, or why it could not. ``fileno`` is the socket that becomes
    readable when the server has sent something, -1 while not connected.
    ``take_focus_changes`` reads what the server sent and answers whether the
    focused window changed since the last call; ``focused_window`` answers the
    focused window, ``None`` where none is focused or it is gone. ``lost`` is
    whether the connection has failed. Every method answers rather than
    raises, and every one but ``fileno`` may block on the server, so a service
    calls them off the loop.
    """

    def connect(self, display: XDisplay) -> str | None: ...

    def fileno(self) -> int: ...

    def take_focus_changes(self) -> bool: ...

    def focused_window(self) -> FocusedWindow | None: ...

    def lost(self) -> bool: ...

    def close(self) -> None: ...


class SteamUrlControl(Protocol):
    """Hands Steam a ``steam://`` URL to execute; answers whether it went out.

    ``False`` where it could not — nothing attached to Steam yet, the
    connection lost — and never raises.
    """

    async def execute_steam_url(self, url: str, /) -> bool: ...


class PendingSyncReader(Protocol):
    """Read seam for the LibraryService pending-sync map.

    SteamGridService (a ROM's SGDB id, where its row holds none) and
    ArtworkService (the cover path the sync staged, the first place its
    cover lookup asks) consult the pending-sync map for ROMs that are
    mid-sync. Exposing
    this as a Protocol avoids a service-to-service concrete import and
    keeps the typed seam narrow to "give me the current mapping".
    """

    def __call__(self) -> dict[int, dict[str, Any]]: ...


class DownloadQueueCleanup(Protocol):
    """Eviction seam for the in-memory ROM download queue.

    Consumed by ``RomRemovalService`` to remove queue entries when a ROM
    is deleted. Exposing this as a Protocol avoids a service-to-service
    concrete import and keeps the typed seam narrow to "evict one entry"
    and "clear all entries".
    """

    def evict(self, rom_id: int) -> None: ...

    def clear(self) -> None: ...


class PruneRunClaim(Protocol):
    """Where a removed-game cleanup registers its run for as long as the run lasts.

    Releasing a run that is not registered changes nothing.
    """

    def register_run(self, run_id: str) -> None: ...

    def release_run(self, run_id: str) -> None: ...


class ConflictRules(Protocol):
    """The conflict rules a use case checks at its entry, in their pinned order.

    ``hold(label, update=…, folder=…, migration=…, sync=…, prune=…,
    refusal_details=…)`` raises the ``Refused`` of the first named rule that
    holds, carrying the caller's ``refusal_details``, so the block does not run;
    with ``prune`` the block runs under an operation named *label*. *label* is the
    endpoint's name. ``hold_until_done`` holds an operation named *label*
    for detached work until *task* ends, and does not hold *task* itself; it
    checks no rule, so it is called inside the ``hold(..., prune=True)`` block
    that started *task*.
    ``acquire_lease`` takes a lease under *key* for Steam writes the frontend
    makes after the call or the event and answers its token;
    ``release_lease`` gives one back by token. ``emit_under_lease`` emits an
    event through *emit_with* under a lease it takes, and gives the lease back
    when the emit raises or nobody heard it. ``hold_start(label, update=…,
    folder=…, migration=…, sync=…)`` is a cleanup's exclusive start: it reserves the
    start first, then checks the named rules, refusing as ``hold`` does, and
    holds the reservation for the block. ``renew_lease`` extends a live lease by token,
    ``wait_for_lease_end`` returns once a lease is released, disowned or past
    its deadline, and ``release_orphaned_leases`` drops every lease and answers
    how many.
    GLOSSARY.md → Conflict rules, Prune conflicts.
    """

    def hold(
        self,
        label: str,
        *,
        update: bool = False,
        folder: bool = False,
        migration: bool = False,
        sync: bool = False,
        prune: bool = False,
        refusal_details: Mapping[str, Any] | None = None,
    ) -> AbstractAsyncContextManager[None]: ...

    def hold_start(
        self,
        label: str,
        *,
        update: bool = False,
        folder: bool = False,
        migration: bool = False,
        sync: bool = False,
    ) -> AbstractAsyncContextManager[None]: ...

    async def hold_until_done(self, task: asyncio.Task[Any], label: str) -> None: ...

    async def acquire_lease(self, key: str) -> str: ...

    async def release_lease(self, token: str) -> None: ...

    async def renew_lease(self, token: str) -> bool: ...

    async def wait_for_lease_end(self, token: str) -> None: ...

    async def release_orphaned_leases(self) -> int: ...

    async def emit_under_lease(self, key: str, emit_with: Callable[[str], Awaitable[bool]]) -> bool: ...
