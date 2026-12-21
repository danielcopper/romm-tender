from __future__ import annotations

from lib.errors import NamedRefused
from lib.path_safety import safe_join

LIBRARY_FOLDER = "roms"


class PlatformFolderUnknown(NamedRefused):
    """A game whose platform RomM names no folder for, so its place in the library is not known."""

    reason = "platform_folder_unknown"


def library_platform_folder(tender_folder: str, platform_folder: str) -> str:
    """Raises :class:`~lib.path_safety.PathTraversalError` where *platform_folder* would leave the library."""
    return safe_join(safe_join(tender_folder, LIBRARY_FOLDER), platform_folder)


def library_game_path(tender_folder: str, platform_folder: str, fs_name: str) -> str:
    """Raises :class:`~lib.path_safety.PathTraversalError` where the game's place would leave the library."""
    return safe_join(library_platform_folder(tender_folder, platform_folder), fs_name)
