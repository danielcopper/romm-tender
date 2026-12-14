"""TenderFolderService — where Tender's folder lies, whether it can be reached, and the user's say over its place.

Owns the use cases of Settings → Tender folder and of Main's notices about
it: answer the place, its state and the drives a place may lie on; check a
typed place and choose one; go back to a folder something is recorded under;
forget what is recorded under a folder. It also creates the folder at start,
makes it ready for a write, and answers the folder rule (GLOSSARY.md →
Conflict rules).

What is recorded under a folder is each store's own answer
(``TenderFolderRecordReader``); this service only asks. The place is stored
in ``settings.json`` through its one writer, and the folder's id — the one
written into ``Tender/`` whenever Tender creates it — in ``kv_config``, so a
reset of the settings does not lose it. Refusals are raised, never returned.
"""

from __future__ import annotations

import contextlib
import os
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from domain.tender_folder import (
    FOLDER_MISSING,
    FOLDER_NAME,
    FOLDER_NOT_CURRENT,
    FOLDER_NOT_WRITABLE,
    PLACE_SETTING,
    TenderPlace,
    already_current,
    current_folder_refusal,
    drive_below,
    drive_not_mounted,
    not_current_message,
    not_writable,
    place_asks,
    place_drive,
    place_setting,
    recorded_elsewhere,
    rom_folder_refusal,
    shown_folder,
    shown_place,
    sources_unreadable,
    tender_parent,
    typed_place,
    unreachable_message,
    unreachable_state,
)
from lib.errors import Refused

if TYPE_CHECKING:
    import asyncio
    from collections.abc import Iterator

    from services.protocols import (
        ConflictRules,
        DebugLogger,
        EmulatorSourcesReader,
        SettingsPersister,
        TenderFolderRecordReader,
        TenderFolderStore,
        UnitOfWorkFactory,
        UuidGen,
        WorkInFlightFn,
    )

# Where the folder's id is recorded.
FOLDER_ID_KEY = "tender_folder_id"

FOLDER_UNREACHABLE = "folder_unreachable"


@dataclass(frozen=True)
class TenderFolderServiceConfig:
    """Frozen wiring bundle handed to ``TenderFolderService.__init__``.

    Carries the folder seam, the emulator sources a place is judged against,
    every store that records something under the folder, the live settings
    dict and its persister, the unit of work the folder's id is kept through
    and the id source, the conflict rules a choice holds, whether a download
    is unfinished, the event loop the I/O is run off, and the debug logger.
    """

    store: TenderFolderStore
    sources: EmulatorSourcesReader
    records: tuple[TenderFolderRecordReader, ...]
    settings: dict[str, Any]
    settings_persister: SettingsPersister
    uow_factory: UnitOfWorkFactory
    uuid_gen: UuidGen
    conflict_rules: ConflictRules
    downloads_unfinished: WorkInFlightFn
    loop: asyncio.AbstractEventLoop
    log_debug: DebugLogger


class TenderFolderService:
    """Answers where Tender's folder lies and whether it can be reached, and stores the user's choice of place."""

    def __init__(self, *, config: TenderFolderServiceConfig) -> None:
        self._store = config.store
        self._sources = config.sources
        self._records = config.records
        self._settings = config.settings
        self._settings_persister = config.settings_persister
        self._uow_factory = config.uow_factory
        self._uuid_gen = config.uuid_gen
        self._conflict_rules = config.conflict_rules
        self._downloads_unfinished = config.downloads_unfinished
        self._loop = config.loop
        self._log_debug = config.log_debug
        self._place_changing = False

    async def get_tender_folder(self) -> dict[str, Any]:
        """The folder's place and state, the folders recorded elsewhere, and the drives a place may lie on.

        ``{"place", "folder", "default", "condition", "unreachable",
        "elsewhere", "drive", "home_free_bytes", "drives_root", "drives"}``:
        ``condition`` is why the folder cannot be used now, or ``None``;
        ``drive`` the drive the place lies on as ``{"kind", "name",
        "mount_point", "connected"}``, ``None`` for a place on no drive;
        ``unreachable`` is that condition only while something is recorded
        under the folder; ``elsewhere`` the other folders something is
        recorded under; ``home_free_bytes`` the space free on the internal
        storage; ``drives_root`` where drives are mounted; ``drives`` each
        writable drive as ``{"name", "mount_point", "kind", "folder",
        "free_bytes"}``.
        """
        return await self._loop.run_in_executor(None, self._state_io)

    async def check_tender_place(self, path: object) -> dict[str, Any]:
        """What to ask before the typed *path* is chosen, or why it may not be.

        ``{"place", "folder", "tender_parent", "existing", "missing"}``
        (:class:`domain.tender_folder.PlaceAsks`). Refuses
        ``place_not_absolute``, ``place_drive_not_mounted``,
        ``place_is_current_folder``, ``place_in_current_folder``,
        ``place_above_current_folder``, ``sources_unreadable``,
        ``place_in_rom_folder`` and ``place_above_rom_folder``.
        """
        text = _typed(path)
        return await self._loop.run_in_executor(None, self._check_io, text)

    async def choose_tender_place(self, path: object) -> dict[str, Any]:
        """Make *path* the folder's place — ``None`` for the default — and answer the state as it now stands.

        Creates the place's missing folders and the folder inside it, and
        refuses as :meth:`check_tender_place` does, and ``place_not_writable``
        where they cannot be created or written. Switches the setting and
        nothing else; an old folder that holds nothing but its id file is
        removed. Refuses ``download_in_progress`` while a download is
        unfinished, so a paused one resumes into the folder it started in, and
        the folder rule refuses until it ends. Holds off a removed-game cleanup,
        which seals into the folder.
        """
        text = None if path is None else _typed(path)
        async with self._conflict_rules.hold("choose_tender_place", prune=True):
            with self._changing_place():
                return await self._loop.run_in_executor(None, self._choose_io, text)

    async def use_recorded_tender_folder(self, folder: object) -> dict[str, Any]:
        """Go back to *folder*, which something is recorded under, as the folder's place; copy nothing.

        Refuses ``invalid_value`` for the current folder and for one nothing is
        recorded under any more, and ``download_in_progress`` as a choice does;
        holds the folder rule and a removed-game cleanup off as a choice does.
        """
        text = _typed(folder)
        async with self._conflict_rules.hold("use_recorded_tender_folder", prune=True):
            with self._changing_place():
                return await self._loop.run_in_executor(None, self._use_recorded_io, text)

    @contextlib.contextmanager
    def _changing_place(self) -> Iterator[None]:
        # Asked and set with no await between, as a download's start re-asks the
        # folder rule and claims its download with none: so one of the two
        # always sees the other.
        if self._downloads_unfinished():
            raise Refused("download_in_progress", _DOWNLOAD_UNFINISHED_MESSAGE)
        self._place_changing = True
        try:
            yield
        finally:
            self._place_changing = False

    async def forget_tender_folder_records(self, folder: object) -> dict[str, Any]:
        """Have every store forget what it recorded under *folder*, and answer the state as it now stands.

        No file is touched. Refuses ``invalid_value`` for a folder nothing is
        recorded under, and for Tender's folder while it can be reached. Holds
        the rules forgetting a download holds; never the folder rule, which
        this is the way out of.
        """
        text = _typed(folder)
        async with self._conflict_rules.hold("forget_tender_folder_records", update=True, migration=True, prune=True):
            return await self._loop.run_in_executor(None, self._forget_io, text)

    def create_at_start(self) -> None:
        """Create the folder where it is missing, nothing is recorded under it and its drive is mounted."""
        place = self._store.place()
        if self._store.condition(place) != FOLDER_MISSING or self._recorded_under(place.folder):
            return
        created = self._store.create_folder(place.place, place.folder, self._folder_id_io())
        self._log_debug(f"[folder] created {place.folder} at start: {created}")

    def do_prepare_for_write(self) -> str:
        """The folder, ready for one write: created where it is missing and nothing is recorded under it.

        Refuses ``folder_unreachable`` where its drive is gone, it cannot be
        written, or it is missing while something is recorded under it.
        """
        place = self._store.place()
        condition = self._store.condition(place)
        if condition is None:
            return place.folder
        if condition == FOLDER_MISSING and not self._recorded_under(place.folder):
            try:
                self._store.create_folder(place.place, place.folder, self._folder_id_io())
            except OSError as exc:
                self._log_debug(f"[folder] could not create {place.folder}: {exc!r}")
                condition = FOLDER_NOT_WRITABLE
            else:
                condition = self._store.condition(place)
            if condition is None:
                return place.folder
        raise _unreachable(place.folder, condition)

    def folder_rule_refusal(self) -> Refused | None:
        """The folder rule's refusal while the place is being changed or the folder is unreachable, or ``None``.

        Asked on the event loop: the stores are asked first, and the folder is
        looked at only where something is recorded under it.
        """
        if self._place_changing:
            return Refused("folder_place_changing", _PLACE_CHANGING_MESSAGE)
        place = self._store.place()
        if not self._recorded_under(place.folder):
            return None
        state = self._store.condition(place)
        return None if state is None else _unreachable(place.folder, state)

    def reach_refusal(self, folder: str) -> Refused | None:
        """Why *folder* cannot be reached now, or ``None``. Looks at the folder.

        The folder the settings name is judged as its place is, its drive
        included; any other folder only by whether it is there and can be
        written.
        """
        place = self._store.place()
        if self._store.resolved(folder) != self._store.resolved(place.folder):
            place = TenderPlace(place=os.path.dirname(folder), mount_point=None, default=False)
        state = self._store.condition(place)
        return None if state is None else _unreachable(folder, state)

    def records_refusal(self, folder: str) -> Refused | None:
        """Why a change to what is recorded under *folder* waits, or ``None``.

        Refuses as :meth:`not_current_refusal` does, and for the folder the
        settings name while its drive is gone, it is missing or it cannot be
        written. Looks at the folder.
        """
        not_current = self.not_current_refusal(folder)
        if not_current is not None:
            return not_current
        place = self._store.place()
        state = self._store.condition(place)
        return None if state is None else _unreachable(place.folder, state)

    def not_current_refusal(self, folder: str) -> Refused | None:
        """Why a change to what is recorded under *folder* waits because the settings name another folder, or ``None``.

        Refuses ``folder_unreachable`` with the state ``folder_not_current``
        whatever *folder*'s own state; looks at no folder's condition.
        """
        place = self._store.place()
        if self._store.resolved(folder) == self._store.resolved(place.folder):
            return None
        return Refused(
            FOLDER_UNREACHABLE, not_current_message(folder, place.folder), folder=folder, state=FOLDER_NOT_CURRENT
        )

    def _state_io(self) -> dict[str, Any]:
        place = self._store.place()
        recorded = self._recorded()
        folder = self._store.resolved(place.folder)
        condition = self._store.condition(place)
        return {
            "place": place.place,
            "folder": place.folder,
            "default": place.default,
            "condition": condition,
            "unreachable": unreachable_state(folder, recorded, condition),
            "elsewhere": [recorded[resolved] for resolved in recorded_elsewhere(folder, recorded)],
            "drive": self._drive_payload(place),
            "home_free_bytes": self._store.free_bytes(self._store.home()),
            "drives_root": self._store.drives_root(),
            "drives": [
                {
                    "name": drive.name,
                    "mount_point": drive.mount_point,
                    "kind": drive.kind,
                    "folder": os.path.join(drive.mount_point, FOLDER_NAME),
                    "free_bytes": drive.free_bytes,
                }
                for drive in self._store.drives()
            ],
        }

    def _drive_payload(self, place: TenderPlace) -> dict[str, Any] | None:
        drive = None if place.default else place_drive(place, self._store.drives_root())
        if drive is None or place.mount_point is None:
            return None
        kind, name = drive
        connected = self._store.is_mount(place.mount_point)
        return {
            # A connected drive is named by its kind as read now, as its tile is.
            "kind": self._store.drive_kind(place.mount_point) if connected else kind,
            "name": name,
            "mount_point": place.mount_point,
            "connected": connected,
        }

    def _check_io(self, text: str) -> dict[str, Any]:
        place = typed_place(text, self._store.home())
        self._judge(place, text)
        asks = place_asks(place, self._store.deepest_existing(place))
        return {
            "place": asks.place,
            "folder": os.path.join(asks.place, FOLDER_NAME),
            "tender_parent": asks.tender_parent,
            "existing": asks.existing,
            "missing": asks.missing,
        }

    def _choose_io(self, text: str | None) -> dict[str, Any]:
        home = self._store.home()
        place = home if text is None else typed_place(text, home)
        if text is not None:
            self._judge(place, text)
        shown = place if text is None else shown_place(text)
        folder = os.path.join(place, FOLDER_NAME)
        try:
            self._store.create_folder(place, folder, self._folder_id_io())
        except OSError as exc:
            self._log_debug(f"[folder] could not create {folder}: {exc!r}")
            raise not_writable(shown) from exc
        if not self._store.writable(folder):
            raise not_writable(shown)
        self._switch(place, self._store.mount_point_of(place), self._mounted_drive(place))
        return self._state_io()

    def _use_recorded_io(self, text: str) -> dict[str, Any]:
        recorded = self._recorded()
        current = self._store.resolved(self._store.place().folder)
        target = self._store.resolved(text)
        if target == current:
            raise Refused("invalid_value", f"{text} is already Tender's folder.")
        if target not in recorded_elsewhere(current, recorded):
            raise Refused("invalid_value", _nothing_recorded(text))
        place = os.path.dirname(os.path.normpath(text))
        drive = drive_below(place, self._store.drives_root())
        mount_point = (
            os.path.join(self._store.drives_root(), drive) if drive is not None else self._store.mount_point_of(place)
        )
        self._switch(place, mount_point, self._mounted_drive(place))
        return self._state_io()

    def _forget_io(self, text: str) -> dict[str, Any]:
        target = self._store.resolved(text)
        if target not in self._recorded():
            raise Refused("invalid_value", _nothing_recorded(text))
        if self.records_refusal(text) is None:
            raise Refused(
                "invalid_value",
                f"{text} is Tender's folder and can be reached, so nothing recorded under it is forgotten.",
            )
        for records in self._records:
            for folder in records.recorded_folders():
                if self._store.resolved(folder) == target:
                    records.forget_records_under(folder)
        self._log_debug(f"[folder] forgot what is recorded under {text}")
        return self._state_io()

    def _judge(self, place: str, text: str) -> None:
        """Refuse *place*, typed as *text*, where its drive is not connected or a folder rules it out.

        Ruled out is a place where Tender's folder would be Tender's current
        folder, lie inside it or hold it — asked first, since it needs no
        source — then one where it would lie inside a source's ROM folder or a
        system's folder, or hold a ROM folder, and any place while the sources,
        or one source's folders, could not be read.
        """
        drive = drive_below(place, self._store.drives_root())
        if drive is not None and not self._store.is_mount(os.path.join(self._store.drives_root(), drive)):
            raise drive_not_mounted(drive)
        folder = self._store.resolved(os.path.join(place, FOLDER_NAME))
        current = self._store.place().folder
        resolved_current = self._store.resolved(current)
        # A typed path that names the current folder itself means that folder,
        # not a Tender folder inside it.
        if tender_parent(place) is not None and self._store.resolved(place) == resolved_current:
            raise already_current(current)
        nested = current_folder_refusal(folder, resolved_current, shown_folder(text), current)
        if nested is not None:
            raise nested
        folders = self._sources.rom_folders()
        if folders is None:
            raise sources_unreadable()
        refusal = rom_folder_refusal(folder, folders, shown_folder(text))
        if refusal is not None:
            raise refusal

    def _mounted_drive(self, place: str) -> tuple[str, str] | None:
        """The kind and name of the drive *place* lies on, where that drive is mounted now."""
        drive = drive_below(place, self._store.drives_root())
        if drive is None:
            return None
        mount_point = os.path.join(self._store.drives_root(), drive)
        if not self._store.is_mount(mount_point):
            return None
        return self._store.drive_kind(mount_point), drive

    def _switch(self, place: str, mount_point: str, drive: tuple[str, str] | None) -> None:
        old: TenderPlace = self._store.place()
        self._settings[PLACE_SETTING] = place_setting(place, mount_point, self._store.home(), drive)
        self._settings_persister.save_settings()
        new = self._store.place()
        self._log_debug(f"[folder] place {old.place} -> {new.place} (mount {new.mount_point})")
        if self._store.resolved(old.folder) != self._store.resolved(new.folder):
            self._store.remove_if_only_id(old.folder)

    def _recorded(self) -> dict[str, str]:
        """Every folder something is recorded under, resolved, mapped to the path a store gave for it."""
        recorded: dict[str, str] = {}
        for records in self._records:
            for folder in records.recorded_folders():
                recorded.setdefault(self._store.resolved(folder), folder)
        return recorded

    def _recorded_under(self, folder: str) -> bool:
        if not self._records:
            return False
        return self._store.resolved(folder) in self._recorded()

    def _folder_id_io(self) -> str:
        """The folder's id, made once and kept."""
        with self._uow_factory() as uow:
            folder_id = uow.kv_config.get(FOLDER_ID_KEY)
            if folder_id is None:
                folder_id = self._uuid_gen.uuid4()
                uow.kv_config.set(FOLDER_ID_KEY, folder_id)
            return folder_id


def _typed(value: object) -> str:
    """*value* off the untrusted wire as a path string; refuses ``invalid_value`` for anything else."""
    if not isinstance(value, str):
        raise Refused("invalid_value", f"A folder is a path, not {value!r}.")
    return value


_DOWNLOAD_UNFINISHED_MESSAGE = (
    "A download is queued, running or paused. Let it finish or cancel it, then choose the place again."
)


_PLACE_CHANGING_MESSAGE = "Tender's folder is being set to another place. Try again in a moment."


def _nothing_recorded(folder: str) -> str:
    return f"Tender has nothing recorded under {folder} any more."


def _unreachable(folder: str, state: str) -> Refused:
    return Refused(FOLDER_UNREACHABLE, unreachable_message(folder, state), folder=folder, state=state)
