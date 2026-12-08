"""Removing the BIOS files Tender itself put on the machine — and only those.

Two kinds of file are Tender's to remove. A file in its firmware store is
removed with every link of Tender's to it (:meth:`FirmwareStore.do_remove`). A
file Tender downloaded into an emulator source's folder before the store
existed is removed at the path its ``downloaded_bios`` record holds, and only
there: having written the file is the authority, and the record is the only
evidence of it, so nothing here consults a status listing, a file's existence
elsewhere, or what the library currently offers.

A row's Delete and the platform-wide Delete share the ONE removal below, and
differ only in which names they select: a second copy of the loop is what the
register's BIOS-delete rule warns about
(``docs/architecture/invariants/firmware-files.md``), since the copies would
drift silently.

A Delete is never refused because a place cannot be reached. A link under a
root the resolver only assumed — or under none it could judge — stays where it
is, keeps its record, and the answer names it. An older download is removed
only inside the BIOS folder RetroDECK names now; one whose file is gone loses
its record without a word. Where RetroDECK's settings could not be read,
RetroDECK is not installed, or it names no BIOS folder, the file stays with its
record, so its Delete stays offered; where it lies outside that folder, the
file stays and its record goes. Each kept entry names its ``kind``, its place,
the folder it was kept in where one is known, and the emulator source the
reason is about; an older download also names its file and ``why`` it was
kept (``settings_unreadable``, ``not_installed``, ``no_bios_folder`` or
``outside_bios_folder``).

A store file recorded under another Tender folder than the settings name
stays with its links and its record while the rest goes, and no Delete is
offered for it: a row's Delete that reaches nothing else is refused with the
reason, and any other Delete answers incomplete with it, saying how many files
it removed beside it. While the folder the settings name cannot be reached, the
folder rule refuses the Delete whole.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, cast

from domain.emulator_sources import RETRODECK
from domain.retrodeck_folders import NO_BIOS_ROOT, FolderRefused
from lib.partial_failure import PartialFailure
from lib.path_safety import is_inside_folder
from services.firmware.older_records import platform_records
from services.firmware.store import held_back_sentence

if TYPE_CHECKING:
    import asyncio
    import logging

    from domain.bios_file import BiosFile
    from services.firmware.listing import FirmwareListing
    from services.firmware.store import FirmwareStore, RemovalOutcome
    from services.protocols import (
        DebugLogger,
        FirmwareFileStore,
        ListingRefiler,
        RetroDeckFolders,
        UnitOfWorkFactory,
    )


KEPT_SETTINGS_UNREADABLE = "settings_unreadable"
KEPT_NOT_INSTALLED = "not_installed"
KEPT_NO_BIOS_FOLDER = "no_bios_folder"
KEPT_OUTSIDE_BIOS_FOLDER = "outside_bios_folder"


def _why_kept(bound: str | FolderRefused | None, path: str) -> str | None:
    """Why an older download at *path* may not be removed under *bound*; ``None`` where it may."""
    if isinstance(bound, FolderRefused):
        return KEPT_NO_BIOS_FOLDER if bound.reason == NO_BIOS_ROOT else KEPT_SETTINGS_UNREADABLE
    if bound is None:
        return KEPT_NOT_INSTALLED
    return None if is_inside_folder(path, bound) else KEPT_OUTSIDE_BIOS_FOLDER


def _kept_older(record: BiosFile, why: str) -> dict[str, str | None]:
    """The answer's entry for an older download a delete left, and why."""
    return {
        "kind": "file",
        "place": record.file_path,
        "folder": os.path.dirname(record.file_path),
        "source": RETRODECK,
        "file_name": record.file_name,
        "why": why,
    }


@dataclass(frozen=True)
class PlatformBiosDeleterConfig:
    """Frozen wiring bundle handed to ``PlatformBiosDeleter.__init__``.

    Holds the listing peer whose cache a removal invalidates, the store peer
    that removes store files and their links, the file store an older download
    is removed through, RetroDECK's folders, whose BIOS folder bounds the
    removal of an older download, the Unit-of-Work factory the older records
    are read and pruned through, the refiling whose last listing says which
    slugs are no platform's own folder, and runtime infrastructure (the debug
    logger included).
    """

    listing: FirmwareListing
    store: FirmwareStore
    firmware_file_store: FirmwareFileStore
    retrodeck_folders: RetroDeckFolders
    uow_factory: UnitOfWorkFactory
    refiling: ListingRefiler
    loop: asyncio.AbstractEventLoop
    logger: logging.Logger
    log_debug: DebugLogger


@dataclass(frozen=True)
class FirmwareDeletionIncomplete(PartialFailure):
    """A BIOS delete that left a file its records name: its removal failed, or it was held back for its folder."""

    deleted_count: int


class PlatformBiosDeleter:
    """Tender's own BIOS files for one platform — the store's and the older downloads — and their removal."""

    def __init__(self, *, config: PlatformBiosDeleterConfig) -> None:
        self._listing = config.listing
        self._store = config.store
        self._files = config.firmware_file_store
        self._retrodeck_folders = config.retrodeck_folders
        self._uow_factory = config.uow_factory
        self._refiling = config.refiling
        self._loop = config.loop
        self._logger = config.logger
        self._log_debug = config.log_debug

    def _delete_io(self, platform_slug: str, platform_folder: str, names: frozenset[str] | None) -> RemovalOutcome:
        """Remove a platform's store files and older downloads named in *names* — every one for ``None``.

        The store files are the ones kept in the platform's folder in RomM,
        *platform_folder*; the older downloads are the ones its page offers
        (:func:`~domain.firmware_platforms.records_of_platform`), recorded under
        its ``fs_slug`` or, shared, under its slug *platform_slug*.

        The one removal, deliberately: both buttons reach it, and they differ
        only in which names they select. Runs in an executor: the store's files
        and links go first, then the older records are read in one short UoW
        and the rows they leave behind dropped in one after their files go
        (ADR-0006). An older download whose file is already gone is not a
        deletion and not an error — its record is dropped and nothing is
        counted or said, wherever it lay.
        """
        outcome = self._store.do_remove(platform_folder, names)
        deleted, kept, errors = outcome.deleted, list(outcome.kept), list(outcome.errors)
        bound = self._retrodeck_folders.bios_folder()
        pruned: list[tuple[str, str]] = []
        for record in platform_records(
            self._uow_factory, self._refiling, self._log_debug, platform_folder, platform_slug
        ):
            if names is not None and record.file_name not in names:
                continue
            removed, drop = self._settle_older(record, bound, kept, errors)
            deleted += removed
            if drop:
                pruned.append((record.platform_folder, record.file_name))
        if pruned:
            with self._uow_factory() as uow:
                for key, file_name in pruned:
                    uow.bios_files.delete(key, file_name)
        return cast("RemovalOutcome", replace(outcome, deleted=deleted, kept=kept, errors=errors))

    def _settle_older(
        self,
        record: BiosFile,
        bound: str | FolderRefused | None,
        kept: list[dict[str, str | None]],
        errors: list[str],
    ) -> tuple[bool, bool]:
        """Remove one older download where it may go; answer whether it went and whether its record goes.

        What stays is added to *kept* with why, and a removal that failed to
        *errors*.
        """
        if not self._files.exists(record.file_path):
            return False, True
        why = _why_kept(bound, record.file_path)
        if why is not None:
            kept.append(_kept_older(record, why))
            return False, why == KEPT_OUTSIDE_BIOS_FOLDER
        try:
            self._files.remove_file(record.file_path)
        except OSError as e:
            self._logger.warning(f"Failed to remove BIOS file {record.file_name}: {e}")
            errors.append(f"{record.file_name}: {e}")
            return False, False
        return True, True

    async def delete_bios_file(
        self, platform_slug, platform_folder, file_name
    ) -> dict[str, Any] | FirmwareDeletionIncomplete:
        """Delete one BIOS file of Tender's — the store file, or an older download — by its name in RomM.

        A name Tender holds nothing under removes nothing and says so; a caller
        cannot widen this into a presence-based delete by passing another name.

        Raises the refusal that held the store file back where that file is
        all the name reached: nothing else was removed, kept or failed.
        """
        outcome = await self._loop.run_in_executor(
            None, self._delete_io, platform_slug, platform_folder, frozenset({file_name})
        )
        self._listing.invalidate()
        if outcome.held_back and not (outcome.deleted or outcome.kept or outcome.errors):
            raise outcome.held_back[0][1]
        incomplete = _incomplete(
            outcome,
            _deleted(outcome.deleted),
            f"Could not delete {outcome.errors[0]}" if outcome.errors else None,
        )
        if incomplete is not None:
            return incomplete
        if outcome.deleted:
            message = f"Deleted {file_name}"
        elif outcome.kept:
            message = f"Left {file_name} where it is"
        else:
            message = f"Nothing to delete for {file_name}"
        return {"success": True, "deleted_count": outcome.deleted, "message": message, "kept": outcome.kept}

    async def delete_platform_bios(self, platform_slug, platform_folder) -> dict[str, Any] | FirmwareDeletionIncomplete:
        """Delete every BIOS file of Tender's for a platform, and every link of Tender's to them."""
        outcome = await self._loop.run_in_executor(None, self._delete_io, platform_slug, platform_folder, None)
        self._listing.invalidate()
        incomplete = _incomplete(
            outcome,
            f"Deleted {outcome.deleted} file(s), {len(outcome.errors)} error(s)"
            if outcome.errors
            else _deleted(outcome.deleted),
        )
        if incomplete is not None:
            return incomplete
        deleted = outcome.deleted
        message = f"Deleted {deleted} BIOS file(s)" if deleted or outcome.kept else "No BIOS files for this platform"
        return {"success": True, "deleted_count": deleted, "message": message, "kept": outcome.kept}


def _deleted(count: int) -> str | None:
    return f"Deleted {count} file(s)" if count else None


def _incomplete(outcome: RemovalOutcome, *said: str | None) -> FirmwareDeletionIncomplete | None:
    if not (outcome.errors or outcome.held_back):
        return None
    lines = [line for line in (*said, held_back_sentence(outcome.held_back)) if line is not None]
    return FirmwareDeletionIncomplete(
        reason="delete_incomplete", message=". ".join(lines), deleted_count=outcome.deleted
    )
