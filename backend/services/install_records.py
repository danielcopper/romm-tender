"""InstallRecords — the installs Tender recorded under its folders, as one of the stores Tender's folder asks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from services.protocols import ForgetDownloadsUnderProvider, UnitOfWorkFactory


@dataclass(frozen=True)
class InstallRecordsConfig:
    """Frozen wiring bundle handed to ``InstallRecords.__init__``."""

    uow_factory: UnitOfWorkFactory
    forget_downloads_under: ForgetDownloadsUnderProvider


class InstallRecords:
    def __init__(self, *, config: InstallRecordsConfig) -> None:
        self._uow_factory = config.uow_factory
        self._forget_downloads_under = config.forget_downloads_under

    def recorded_folders(self) -> frozenset[str]:
        with self._uow_factory() as uow:
            return uow.rom_installs.get_folders()

    def forget_records_under(self, folder: str) -> None:
        self._forget_downloads_under()(folder)
