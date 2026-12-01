"""InstallBounds — the folder a removal of an install's content stays inside, and what holds a change to it back.

An install in RetroDECK's folder is bounded by its system's own ROM folder; an
install in the library by its platform's folder there,
``<Tender's folder>/roms/<the platform's folder in RomM>/``, and it waits
while that Tender folder cannot be reached.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.retrodeck_folders import FolderRefused
from domain.rom_install import LIBRARY_FOLDER
from lib.errors import NamedRefused, Refused
from lib.path_safety import PathTraversalError, safe_join

if TYPE_CHECKING:
    from collections.abc import Sequence

    from domain.refusal import DomainRefused
    from domain.rom_install import RomInstall
    from services.protocols import RetroDeckFolders, TenderFolderRecordsRefusalFn, UnitOfWorkFactory


class PlatformFolderUnknown(NamedRefused):
    """A library install whose game holds no platform folder in RomM yet, so its bound is not known."""

    reason = "platform_folder_unknown"


_PLATFORM_FOLDER_UNKNOWN_MESSAGE = (
    "Tender does not know this game's platform folder in RomM yet, so it cannot tell where its files may be "
    "removed. Sync the library, then try again."
)


@dataclass(frozen=True)
class InstallBoundsConfig:
    """Frozen wiring bundle handed to ``InstallBounds.__init__``."""

    retrodeck_folders: RetroDeckFolders
    records_refusal: TenderFolderRecordsRefusalFn
    uow_factory: UnitOfWorkFactory


class InstallBounds:
    """Answers ``InstallBoundReader`` for every install, in RetroDECK's folder or in the library."""

    def __init__(self, *, config: InstallBoundsConfig) -> None:
        self._retrodeck_folders = config.retrodeck_folders
        self._records_refusal = config.records_refusal
        self._uow_factory = config.uow_factory

    def refusal(self, install: RomInstall) -> Refused | None:
        return None if install.folder is None else self._records_refusal(install.folder)

    def bounds(self, installs: Sequence[RomInstall]) -> dict[int, str | Refused | DomainRefused] | FolderRefused:
        retrodeck = [install for install in installs if install.folder is None]
        folders = self._retrodeck_folders.rom_folders(install.system for install in retrodeck) if retrodeck else {}
        if isinstance(folders, FolderRefused):
            return folders
        answer: dict[int, str | Refused | DomainRefused] = {
            install.rom_id: folders[install.system] for install in retrodeck
        }
        library = [(install.rom_id, install.folder) for install in installs if install.folder is not None]
        if not library:
            return answer
        with self._uow_factory() as uow:
            platform_folders = {
                rom_id: rom.platform_fs_slug if (rom := uow.roms.get(rom_id)) is not None else None
                for rom_id, _ in library
            }
        refusals: dict[str, Refused | None] = {}
        for rom_id, folder in library:
            if folder not in refusals:
                refusals[folder] = self._records_refusal(folder)
            refusal = refusals[folder]
            answer[rom_id] = refusal if refusal is not None else _library_bound(folder, platform_folders[rom_id])
        return answer


def _library_bound(folder: str, platform_folder: str | None) -> str | Refused:
    if platform_folder is None:
        return PlatformFolderUnknown(_PLATFORM_FOLDER_UNKNOWN_MESSAGE)
    try:
        return safe_join(safe_join(folder, LIBRARY_FOLDER), platform_folder)
    except PathTraversalError as exc:
        return Refused("path_traversal", f"The game's platform folder in RomM leaves the library: {exc}")
