"""InstallBounds — the folder a removal of an install's content stays inside, and what holds a change to it back."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.retrodeck_folders import FolderRefused, folder_of, no_rom_root
from domain.rom_install import RemovalBounds
from lib.errors import NamedRefused, Refused
from lib.library_folder import library_platform_folder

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

    def bounds(self, installs: Sequence[RomInstall]) -> RemovalBounds[Refused | DomainRefused]:
        retrodeck = [install for install in installs if install.folder is None]
        systems = [install.system for install in retrodeck if install.system is not None]
        folders = self._retrodeck_folders.rom_folders(systems) if retrodeck else {}
        answer: dict[int, str | Refused | DomainRefused] = {
            install.rom_id: no_rom_root() if install.system is None else folder_of(folders, install.system)
            for install in retrodeck
        }
        library = [(install.rom_id, install.folder) for install in installs if install.folder is not None]
        if not library:
            return RemovalBounds(by_rom_id=answer, whole=folders if isinstance(folders, FolderRefused) else None)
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
        return RemovalBounds(by_rom_id=answer, whole=None)


def _library_bound(folder: str, platform_folder: str | None) -> str | Refused:
    if platform_folder is None:
        return PlatformFolderUnknown(_PLATFORM_FOLDER_UNKNOWN_MESSAGE)
    try:
        return library_platform_folder(folder, platform_folder)
    except ValueError as exc:
        return Refused("path_traversal", f"The game's platform folder in RomM is no folder inside the library: {exc}")
