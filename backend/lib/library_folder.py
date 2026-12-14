"""Where a platform's games lie in Tender's library: ``<Tender folder>/roms/<the platform's folder in RomM>``."""

from __future__ import annotations

from lib.path_safety import safe_join

LIBRARY_FOLDER = "roms"


def library_platform_folder(tender_folder: str, platform_folder: str) -> str:
    """Raises :class:`~lib.path_safety.PathTraversalError` where *platform_folder* would leave the library."""
    return safe_join(safe_join(tender_folder, LIBRARY_FOLDER), platform_folder)
