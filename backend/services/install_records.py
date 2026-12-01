"""InstallRecords — the installs Tender recorded under its folders, as one of the stores Tender's folder asks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import asyncio

    from services.protocols import DownloadQueueCleanup, UnitOfWorkFactory


@dataclass(frozen=True)
class InstallRecordsConfig:
    """Frozen wiring bundle handed to ``InstallRecords.__init__``."""

    uow_factory: UnitOfWorkFactory
    download_queue_cleanup: DownloadQueueCleanup
    loop: asyncio.AbstractEventLoop


class InstallRecords:
    """Answers which Tender folders an install is recorded under, and forgets the installs under one."""

    def __init__(self, *, config: InstallRecordsConfig) -> None:
        self._uow_factory = config.uow_factory
        self._download_queue_cleanup = config.download_queue_cleanup
        self._loop = config.loop

    def recorded_folders(self) -> frozenset[str]:
        """Every Tender folder an install is recorded under."""
        with self._uow_factory() as uow:
            return uow.rom_installs.get_folders()

    def forget_records_under(self, folder: str) -> None:
        """Drop every install record under *folder* and its download-queue entry, as forgetting a download does.

        Deletes no file. Called from a worker thread: the queue entries are
        dropped on the event loop, which owns the queue.
        """
        with self._uow_factory() as uow:
            forgotten = [install.rom_id for install in uow.rom_installs.iter_all() if install.folder == folder]
            for rom_id in forgotten:
                uow.rom_installs.delete(rom_id)
        for rom_id in forgotten:
            self._loop.call_soon_threadsafe(self._download_queue_cleanup.evict, rom_id)
