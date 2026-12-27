"""Tender's firmware store: fetching a file into it, the links into emulator sources, and removing both.

The only writer of a store record and of a link record, and the only code that
places or removes a link of Tender's. A file is fetched into the store first and
kept only on the checksum RomM states for it; links follow from the store.
Bringing them up to date (:meth:`FirmwareStore.do_update_links`) places, puts
back, rewrites and removes them — after a download, after a replacement, and
whenever the panel asks; besides it, "Replace…" places the one link at the place
it cleared (:meth:`FirmwareStore.do_place_link`), and a delete and forgetting
Tender's folder remove the links of the files they take. Which link goes where is
:mod:`domain.firmware_places` and :mod:`domain.firmware_rows`; this module looks
at the places and carries the plan out.

Every method is blocking and is run off the event loop by its caller. Nothing
here checks a conflict rule: the use cases in
:class:`services.firmware.FirmwareService` do. A write into the store goes
through Tender's folder made ready for it, which refuses where the folder cannot
be reached. A store file recorded under another Tender folder than the settings
name is held back (:class:`StoreFileHeldBack`): save by forgetting the folder it
is recorded under, it is neither deleted nor replaced, and no link to it is
placed or removed.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

from domain.firmware_places import plan_link_update, root_over, wanted_refusal
from domain.firmware_rows import OwnedLinks, StoreCopy, leaves_its_folder, wanted_links, wants_place
from domain.firmware_store import (
    BACKUP_FOLDER,
    STORE_FOLDER,
    FirmwareLink,
    StoredFirmware,
    backup_path,
    backup_stamp,
)
from domain.firmware_wants import SourceCatalogues
from domain.platform_system import UNASKED, PlatformKeys
from domain.rom_files import TMP_EXT
from lib.errors import NamedRefused, Refused, with_system_text
from lib.path_safety import PathTraversalError, safe_join

if TYPE_CHECKING:
    import logging
    from collections.abc import Callable, Iterable, Mapping, Sequence

    from domain.firmware_places import LinkUpdatePlan, PlaceLook, WantedLink
    from domain.platform_system import SystemArgument
    from domain.source_roots import SourceRoots
    from services.protocols import (
        Clock,
        FirmwareFileStore,
        FirmwarePlatformResolver,
        PlatformSystems,
        PrepareTenderFolderFn,
        RommFirmwareApi,
        TenderFolderNotCurrentRefusalProvider,
        UnitOfWorkFactory,
    )

# The reason a download whose bytes do not match RomM's checksum is refused with.
DOWNLOAD_DAMAGED = "bios_download_damaged"


class StoreFileHeldBack(NamedRefused):
    """A store file recorded under another Tender folder than the settings name: neither deleted nor replaced."""

    reason = "folder_unreachable"


@dataclass(frozen=True)
class FirmwareStoreConfig:
    """Frozen wiring bundle handed to ``FirmwareStore.__init__``.

    Holds the RomM API the bytes come from, the file store every look and
    write goes through, the resolver seam that answers each enabled source's
    demand and roots, the seam that answers which platforms RomM listed and
    the system each is, Tender's folder made ready for a write and why the
    records under another Tender folder than the settings name may not
    change, the Unit-of-Work factory the records are kept through, the clock
    a record and a backup are stamped by, Tender's data folder the backups go
    under, and the logger.
    """

    romm_api: RommFirmwareApi
    firmware_file_store: FirmwareFileStore
    platform_firmware_resolver: FirmwarePlatformResolver
    platform_systems: PlatformSystems
    prepare_folder: PrepareTenderFolderFn
    not_current_refusal: TenderFolderNotCurrentRefusalProvider
    uow_factory: UnitOfWorkFactory
    clock: Clock
    data_dir: str
    logger: logging.Logger


@dataclass(frozen=True)
class StoreRecords:
    """Every store record and every link record, read in one short UoW."""

    stored: tuple[StoredFirmware, ...]
    links: dict[str, FirmwareLink]


@dataclass(frozen=True)
class StoreView:
    """Every store file as the rows and the link update read it, off one :class:`StoreRecords`."""

    copies: tuple[StoreCopy, ...]
    owned: OwnedLinks
    held: Mapping[str, str]

    def copies_of(self, platform_folder: str) -> tuple[StoreCopy, ...]:
        return tuple(copy for copy in self.copies if copy.platform_folder == platform_folder)


@dataclass(frozen=True)
class FetchOutcome:
    """What fetching one file into the store did: whether it was downloaded, and where a file in the way went."""

    file_name: str
    downloaded: bool
    backup: str | None = None


@dataclass
class LinkOutcome:
    """What one update of a platform's links did, over every enabled source."""

    placed: int = 0
    left_in_place: int = 0
    removed: int = 0
    failed: list[dict[str, str | None]] = field(default_factory=list)

    def payload(self) -> dict[str, Any]:
        return {
            "placed": self.placed,
            "left_in_place": self.left_in_place,
            "removed": self.removed,
            "link_failures": list(self.failed),
        }


@dataclass
class RemovalOutcome:
    """What removing store files did: how many went, the links kept, what could not be removed, and what was held back.

    A link is kept only because the root it lies under could not be read —
    one the resolver only assumed, or any of a source whose roots could not be
    asked. Each kept entry names its ``kind`` (``link``), its place, the
    folder it was kept in where one is known, and the source whose settings
    could not be read. Each held-back entry is a store file's name and its
    refusal.
    """

    deleted: int = 0
    kept: list[dict[str, str | None]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    held_back: list[tuple[str, StoreFileHeldBack]] = field(default_factory=list)


def held_back_sentence(held_back: Sequence[tuple[str, StoreFileHeldBack]]) -> str | None:
    """What a press says about the store files it held back, with the first one's reason; ``None`` for none."""
    if not held_back:
        return None
    first, refusal = held_back[0]
    left = f"Left {first} where it is" if len(held_back) == 1 else f"Left {len(held_back)} file(s) where they are"
    return f"{left}: {refusal.message}"


class FirmwareStore:
    """Tender's firmware store and the links into the emulator sources."""

    def __init__(self, *, config: FirmwareStoreConfig) -> None:
        self._romm_api = config.romm_api
        self._files = config.firmware_file_store
        self._resolver = config.platform_firmware_resolver
        self._platform_systems = config.platform_systems
        self._prepare_folder = config.prepare_folder
        self._not_current_refusal = config.not_current_refusal
        self._uow_factory = config.uow_factory
        self._clock = config.clock
        self._data_dir = config.data_dir
        self._logger = config.logger

    def backup_root(self) -> str:
        """The folder every replaced file's backup goes under, each in a folder of its own date and time."""
        return os.path.join(self._data_dir, *BACKUP_FOLDER)

    # ── Records ──────────────────────────────────────────────

    def do_read_records(self) -> StoreRecords:
        """Every store and link record, in one short read UoW."""
        with self._uow_factory() as uow:
            stored = tuple(uow.firmware_store.iter_all())
            links = {link.place: link for link in uow.firmware_links.iter_all()}
        return StoreRecords(stored=stored, links=links)

    def store_path(self, stored: StoredFirmware) -> str:
        """Where *stored* lies: below its Tender folder, its platform folder and its name in RomM."""
        return _in_platform_folder(stored.folder, stored.platform_folder, stored.file_name)

    def do_view(self, records: StoreRecords) -> StoreView:
        """Every store file of *records*, looked at on disk, and the Tender folder each one held back lies under."""
        held_back = self._held_back(records.stored)
        copies: list[StoreCopy] = []
        for stored in records.stored:
            path = self._path_or_none(stored)
            if path is None:
                continue
            copies.append(
                StoreCopy(
                    file_name=stored.file_name,
                    md5=stored.md5,
                    platform_folder=stored.platform_folder,
                    path=path,
                    present=self._files.exists(path),
                    held_under=None if held_back[stored.folder] is None else stored.folder,
                )
            )
        return StoreView(
            copies=tuple(copies),
            owned=OwnedLinks(
                store_targets={copy.path: copy.platform_folder for copy in copies},
                present=frozenset(copy.path for copy in copies if copy.present),
                records=records.links,
            ),
            held={copy.path: copy.held_under for copy in copies if copy.held_under is not None},
        )

    def _path_or_none(self, stored: StoredFirmware) -> str | None:
        try:
            return self.store_path(stored)
        except PathTraversalError as exc:
            self._logger.warning(f"Skipping a firmware store record with an unsafe name: {exc}")
            return None

    # ── Fetching into the store ──────────────────────────────

    def do_fetch(self, platform_slug: str, platform_folder: str, firmware: dict[str, Any]) -> FetchOutcome:
        """Fetch the library file *firmware* into *platform_folder*'s store folder, kept only on RomM's checksum.

        *platform_slug* is that platform's slug, recorded beside the folder.

        A file already recorded there with the same checksum is not fetched
        again. A file lying there with no record is taken over where its bytes
        match the checksum, and otherwise moved to the backup folder first.

        Refuses ``folder_unreachable`` for Tender's folder, and raises
        :class:`StoreFileHeldBack` for a file recorded under another Tender
        folder than the settings name, before anything is written;
        ``no_checksum`` where RomM states none, ``path_traversal`` for a name
        or a platform that leaves the store, ``bios_download_failed`` where
        this device could not write the file and :data:`DOWNLOAD_DAMAGED`
        where the bytes did not match. A RomM error propagates as it was
        raised.
        """
        name = firmware.get("file_name", "")
        md5 = str(firmware.get("md5_hash") or "").lower()
        if not md5:
            raise Refused("no_checksum", f"RomM states no checksum for {name}, so Tender cannot check a download.")
        record = self._record_of(platform_folder, name)
        if record is not None and (held := self._held_back((record,))[record.folder]) is not None:
            raise held
        folder = self._prepare_folder()
        stored = self._stored(platform_slug, platform_folder, name, folder, md5, firmware)
        try:
            if leaves_its_folder(name):
                raise PathTraversalError(f"not a name below its folder: {name!r}")
            path = _in_platform_folder(folder, platform_folder, name)
        except PathTraversalError as exc:
            self._logger.error(f"Rejected firmware {name!r} for platform folder {platform_folder!r}: {exc}")
            raise Refused(
                "path_traversal", "Server sent an unsafe firmware file name or platform — download aborted"
            ) from exc
        backup = None
        if self._files.exists(path):
            if record is not None and record.md5 == md5:
                return FetchOutcome(file_name=name, downloaded=False)
            if record is None:
                if self._files.checksum_md5(path).lower() == md5:
                    self._save(stored)
                    return FetchOutcome(file_name=name, downloaded=False)
                backup = self._backup(path)
        self._download(firmware, path, md5)
        self._save(stored)
        self._logger.info(f"Firmware downloaded into the store: {name} -> {path}")
        return FetchOutcome(file_name=name, downloaded=True, backup=backup)

    def _download(self, firmware: dict[str, Any], path: str, md5: str) -> None:
        name = firmware.get("file_name", "")
        tmp = path + TMP_EXT
        try:
            self._files.make_dirs(os.path.dirname(path))
            self._romm_api.download_firmware(int(firmware["id"]), name, tmp)
        except Exception as exc:
            self._files.remove_file(tmp)
            if isinstance(exc, OSError):
                self._logger.error(f"Failed to download firmware {name}: {exc}")
                raise Refused(
                    "bios_download_failed",
                    with_system_text(f"{name} could not be downloaded: it could not be written on this device", exc),
                ) from exc
            raise
        if self._files.checksum_md5(tmp).lower() != md5:
            self._files.remove_file(tmp)
            self._logger.warning(f"Firmware {name} did not match the checksum RomM states; discarded")
            raise Refused(DOWNLOAD_DAMAGED, "The download was damaged. Try again.")
        self._files.rename(tmp, path)

    def _record_of(self, platform_folder: str, name: str) -> StoredFirmware | None:
        with self._uow_factory() as uow:
            return uow.firmware_store.get(platform_folder, name)

    def _stored(
        self, platform_slug: str, platform_folder: str, name: str, folder: str, md5: str, firmware: dict[str, Any]
    ) -> StoredFirmware:
        """The record a fetch of *firmware* writes, built before anything is written so bad metadata writes nothing."""
        try:
            return StoredFirmware.mark_downloaded(
                platform_folder=platform_folder,
                platform_slug=platform_slug,
                file_name=name,
                folder=folder,
                md5=md5,
                size=int(firmware.get("file_size_bytes") or 0),
                downloaded_at=self._clock.now().isoformat(),
                firmware_id=firmware.get("id"),
            )
        except ValueError as exc:
            raise Refused("invalid_firmware", f"Invalid firmware metadata: {exc}") from exc

    def _save(self, stored: StoredFirmware) -> None:
        with self._uow_factory() as uow:
            uow.firmware_store.save(stored)

    def _backup(self, path: str) -> str:
        """Move the file at *path* to the backup folder under its whole path, and answer where it went."""
        destination = backup_path(self._data_dir, backup_stamp(self._clock.now()), path)
        self._files.move_aside(path, destination)
        self._logger.info(f"Moved {path} to {destination}")
        return destination

    # ── The links ────────────────────────────────────────────

    def do_update_links(self, platform_folder: str, system: SystemArgument | None) -> LinkOutcome:
        """Bring the links of the platform RomM keeps in *platform_folder* up to date in every enabled source.

        Downloads nothing.

        A platform with no system to ask about has no emulator to link for,
        and only its records are looked at. Before a link nobody on this
        platform wants goes, every other platform is asked whether it still
        wants the place (:meth:`_kept_for_others`).
        """
        reading = self._resolver.every_source(system) if system is not None else SourceCatalogues()
        catalogues = reading.read
        records = self.do_read_records()
        view = self.do_view(records)
        copies = view.copies_of(platform_folder)
        wanted: list[WantedLink] = []
        looks: dict[str, PlaceLook] = {}
        for catalogue in catalogues:
            for want, placement in wanted_links(catalogue.linkable(), platform_folder, catalogue.source or "", copies):
                look = looks.setdefault(want.place, self._files.look(want.place))
                refusal = wanted_refusal(
                    want.place,
                    look,
                    catalogue.roots,
                    target=want.target,
                    unreadable=placement.place_unreadable,
                    held=view.held,
                    present=view.owned.present,
                )
                wanted.append(replace(want, refusal=refusal))
        roots = self._resolver.source_roots()
        blocked: set[str] = set()
        for place, link in records.links.items():
            if link.platform_folder != platform_folder:
                continue
            looks.setdefault(place, self._files.look(place))
            if _blocked(place, roots.get(link.source)):
                blocked.add(place)
        judged = frozenset(
            catalogue.source for catalogue in catalogues if catalogue.source is not None and not catalogue.sealed
        )
        wanted_here = {want.place for want in wanted}
        unwanted = {
            (link.source, place): link
            for place, link in records.links.items()
            if link.platform_folder == platform_folder
            and link.source in judged
            and place not in blocked
            and place not in wanted_here
        }
        plan = plan_link_update(
            platform_folder,
            wanted,
            looks,
            store_targets=view.owned.store_targets,
            present=view.owned.present,
            records=records.links,
            blocked=frozenset(blocked),
            judged=judged,
            wanted_elsewhere=self._kept_for_others(platform_folder, system, records, copies, unwanted),
            held=frozenset(view.held),
        )
        return self._carry_out(plan)

    def _held_back(self, stored: Iterable[StoredFirmware]) -> dict[str, StoreFileHeldBack | None]:
        not_current = self._not_current_refusal()
        held_back: dict[str, StoreFileHeldBack | None] = {}
        for folder in {each.folder for each in stored}:
            refusal = not_current(folder)
            held_back[folder] = None if refusal is None else StoreFileHeldBack(refusal.message, **refusal.details)
        return held_back

    def _kept_for_others(
        self,
        platform_folder: str,
        system: SystemArgument | None,
        records: StoreRecords,
        copies: Sequence[StoreCopy],
        unwanted: Mapping[tuple[str, str], FirmwareLink],
    ) -> frozenset[tuple[str, str]]:
        """Which *unwanted* links, by source and place, another platform still wants — or might.

        The platforms asked, each by its slug and its folder, are every one
        whose ids are kept — each one RomM listed at the last sync, and any
        kept since — and every one Tender holds store files for, less this
        platform's own folder: a folder that shares its slug may be another
        system, so it is asked too (#2217 D16). Every system a platform's
        answer names is asked, each on its own — a switched-off one, one not
        set up here, each of several — since its emulator may want the place
        once it is switched on or set up; a platform with no system wants
        nothing, a system this platform's own adds nothing, and every other
        system is read once. An emulator its source states is not
        installed wants nothing, and so does one whose wants the resolver could
        not read, since it states no place for it; a sealed list's places are
        wanted. Where a platform or a source could not be read — no listing
        was ever kept, a platform's system could not be asked, a source could
        not be read for a system — what it might want is kept, never counted
        as nothing, and the next update asks again.
        """
        if not unwanted:
            return frozenset()
        systems = self._other_systems(platform_folder, system, records)
        if systems is None:
            return frozenset(unwanted)
        by_name = {copy.file_name: copy for copy in copies}
        kept: set[tuple[str, str]] = set()
        for other_system in systems:
            reading = self._resolver.every_source(other_system)
            kept.update(key for key in unwanted if key[0] in reading.unread)
            for catalogue in reading.read:
                placements = catalogue.linkable()
                kept.update(
                    (source, place)
                    for (source, place), link in unwanted.items()
                    if source == catalogue.source and wants_place(placements, place, by_name.get(link.file_name))
                )
            if len(kept) == len(unwanted):
                break
        return frozenset(kept)

    def _other_systems(
        self, platform_folder: str, system: SystemArgument | None, records: StoreRecords
    ) -> list[SystemArgument] | None:
        """Every system the other platforms name, each once and not this platform's own, for :meth:`_kept_for_others`.

        ``None`` where they cannot all be named: no listing was ever kept, or a
        platform's system could not be asked.
        """
        listed = self._platform_systems.listed_platforms()
        if listed is None:
            return None
        stored = {PlatformKeys.of(each.platform_slug, each.platform_folder) for each in records.stored}
        others = sorted(
            (keys for keys in listed | stored if keys.kept_as != platform_folder),
            key=lambda keys: (keys.slug, keys.folder or ""),
        )
        systems: list[SystemArgument] = []
        for other in others:
            answer = self._platform_systems.platform_system(other)
            if answer.state == UNASKED:
                return None
            for named in answer.wanting_systems():
                if named != system and named not in systems:
                    systems.append(named)
        return systems

    def _carry_out(self, plan: LinkUpdatePlan) -> LinkOutcome:
        outcome = LinkOutcome(left_in_place=plan.left_in_place)
        saved: list[FirmwareLink] = []
        dropped: list[str] = []
        for want in (*plan.place, *plan.replace):
            if want in plan.replace and not self._try(outcome, want, lambda w=want: self._files.remove_link(w.place)):
                continue
            if self._try(outcome, want, lambda w=want: self._files.symlink(w.target or "", w.place)):
                outcome.placed += 1
                saved.append(self._link_record(want))
        for place in plan.remove:
            try:
                self._files.remove_link(place)
            except OSError as exc:
                self._logger.warning(f"Could not remove Tender's link at {place}: {exc}")
                continue
            outcome.removed += 1
            dropped.append(place)
        saved.extend(self._link_record(want) for want in plan.record)
        dropped.extend(place for place in plan.drop if place not in dropped)
        self._write_links(saved, [place for place in dropped if place not in {link.place for link in saved}])
        return outcome

    def _try(self, outcome: LinkOutcome, want: WantedLink, act: Callable[[], None]) -> bool:
        try:
            act()
        except OSError as exc:
            self._logger.warning(f"Could not place a link at {want.place}: {exc}")
            outcome.failed.append(
                {"place": want.place, "file_name": want.file_name, "reason": exc.strerror or str(exc)}
            )
            return False
        return True

    def _link_record(self, want: WantedLink) -> FirmwareLink:
        return FirmwareLink.mark_placed(
            place=want.place,
            target=want.target or "",
            platform_folder=want.platform_folder,
            file_name=want.file_name or os.path.basename(want.target or ""),
            source=want.source,
            placed_at=self._clock.now().isoformat(),
        )

    def _write_links(self, saved: Iterable[FirmwareLink], dropped: Iterable[str]) -> None:
        with self._uow_factory() as uow:
            for place in dropped:
                uow.firmware_links.delete(place)
            for link in saved:
                uow.firmware_links.save(link)

    def do_place_link(self, place: str, target: str, platform_folder: str, source: str) -> None:
        """Place one link at the free *place* naming *target*, and record it; an ``OSError`` propagates."""
        self._files.symlink(target, place)
        self._write_links(
            [
                FirmwareLink.mark_placed(
                    place=place,
                    target=target,
                    platform_folder=platform_folder,
                    file_name=os.path.basename(target),
                    source=source,
                    placed_at=self._clock.now().isoformat(),
                )
            ],
            (),
        )

    def do_back_up(self, path: str) -> str:
        """Move the file at *path* to the backup folder, and answer where it went."""
        return self._backup(path)

    # ── Removing ─────────────────────────────────────────────

    def do_remove(self, platform_folder: str, names: frozenset[str] | None) -> RemovalOutcome:
        """Remove *platform_folder*'s store files named in *names* — all of them for ``None`` — and every link to each.

        A link is removed only while it still points at the store file, and
        only where its place may be touched: one under a root the resolver
        only assumed, or one whose source's roots could not be asked, stays
        with its record, and the outcome names it. A file recorded under
        another Tender folder than the settings name stays with its links and
        its record, and the outcome names it with its refusal. Only Tender's
        own files and links are ever removed.
        """
        records = self.do_read_records()
        roots = self._resolver.source_roots()
        outcome = RemovalOutcome()
        removed_links: list[str] = []
        removed_files: list[tuple[str, str]] = []
        taken = [
            stored
            for stored in records.stored
            if stored.platform_folder == platform_folder and (names is None or stored.file_name in names)
        ]
        held_back = self._held_back(taken)
        for stored in taken:
            held = held_back[stored.folder]
            if held is not None:
                outcome.held_back.append((stored.file_name, held))
                continue
            path = self._path_or_none(stored)
            if path is None:
                continue
            removed_links += self._remove_links_to(path, records.links.values(), roots, outcome)
            if self._remove_stored_file(stored, path, outcome):
                removed_files.append((stored.platform_folder, stored.file_name))
        with self._uow_factory() as uow:
            for place in removed_links:
                uow.firmware_links.delete(place)
            for platform, name in removed_files:
                uow.firmware_store.delete(platform, name)
        return outcome

    def _remove_links_to(
        self,
        path: str,
        links: Iterable[FirmwareLink],
        roots: dict[str, SourceRoots | None],
        outcome: RemovalOutcome,
    ) -> list[str]:
        """Remove every link of Tender's to the store file at *path* that may be touched; answer the places that went.

        A link whose place may not be touched is added to *outcome*'s kept,
        a removal that failed to its errors; neither is answered.
        """
        removed: list[str] = []
        for link in links:
            if link.target != path:
                continue
            source_roots = roots.get(link.source)
            if _blocked(link.place, source_roots):
                outcome.kept.append(
                    {
                        "kind": "link",
                        "place": link.place,
                        "folder": _assumed_folder(link.place, source_roots),
                        "source": link.source,
                    }
                )
                continue
            if self._files.look(link.place).link_target == path:
                try:
                    self._files.remove_link(link.place)
                except OSError as exc:
                    outcome.errors.append(f"{link.place}: {exc}")
                    continue
            removed.append(link.place)
        return removed

    def _remove_stored_file(self, stored: StoredFirmware, path: str, outcome: RemovalOutcome) -> bool:
        """Remove the store file at *path* where it is on disk; answer whether its record goes.

        A removal counts in *outcome*'s deleted, and one that failed goes to
        its errors and keeps the record.
        """
        if not self._files.exists(path):
            return True
        try:
            self._files.remove_file(path)
        except OSError as exc:
            self._logger.warning(f"Failed to remove BIOS file {stored.file_name}: {exc}")
            outcome.errors.append(f"{stored.file_name}: {exc}")
            return False
        outcome.deleted += 1
        return True

    # ── What is recorded under Tender's folder ───────────────

    def recorded_folders(self) -> frozenset[str]:
        """Every Tender folder a store file is recorded under."""
        with self._uow_factory() as uow:
            return uow.firmware_store.get_folders()

    def forget_records_under(self, folder: str) -> None:
        """Forget every store file recorded under *folder*, and remove Tender's links to them; delete no file.

        A link goes only while it still points at the recorded store path and
        its place may be touched; one under a root the resolver only assumed,
        or of a source whose roots could not be asked, stays, its record
        forgotten with the rest.
        """
        records = self.do_read_records()
        roots = self._resolver.source_roots()
        forgotten = [stored for stored in records.stored if stored.folder == folder]
        paths = {path for stored in forgotten if (path := self._path_or_none(stored)) is not None}
        dropped = []
        for link in records.links.values():
            if link.target not in paths:
                continue
            dropped.append(link.place)
            if (
                not _blocked(link.place, roots.get(link.source))
                and self._files.look(link.place).link_target == link.target
            ):
                try:
                    self._files.remove_link(link.place)
                except OSError as exc:
                    self._logger.warning(f"Could not remove Tender's link at {link.place}: {exc}")
        with self._uow_factory() as uow:
            for place in dropped:
                uow.firmware_links.delete(place)
            for stored in forgotten:
                uow.firmware_store.delete(stored.platform_folder, stored.file_name)


def _in_platform_folder(folder: str, platform_folder: str, name: str) -> str:
    """*name* in *platform_folder*'s store folder, refused where either leaves the folder it is joined onto.

    Joined one segment at a time, so a platform cannot leave the store and a
    server-supplied name cannot reach another platform's folder.
    """
    return safe_join(safe_join(safe_join(folder, STORE_FOLDER), platform_folder), name)


def _blocked(place: str, roots: SourceRoots | None) -> bool:
    """May *place* not be touched now — under a root the resolver only assumed, or with no roots to judge it by?"""
    if roots is None:
        return True
    root = root_over(place, roots)
    return root is not None and root.assumed


def _assumed_folder(place: str, roots: SourceRoots | None) -> str | None:
    root = root_over(place, roots) if roots is not None else None
    return root.path if root is not None else None
