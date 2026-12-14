from __future__ import annotations

from lib.errors import NamedRefused
from lib.path_safety import PathTraversalError, safe_join

LIBRARY_FOLDER = "roms"


class PlatformFolderUnknown(NamedRefused):
    """A game whose platform RomM names no folder for, so its place in the library is not known."""

    reason = "platform_folder_unknown"


def library_platform_folder(tender_folder: str, platform_folder: str) -> str:
    """Raises :class:`~lib.path_safety.PathTraversalError` where *platform_folder* would leave the library."""
    if "\x00" in platform_folder:
        raise PathTraversalError("platform folder contains a NUL byte")
    return safe_join(safe_join(tender_folder, LIBRARY_FOLDER), platform_folder)
