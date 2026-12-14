"""Where one download lands in the library, taken once when it is admitted."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from domain.platform_system import SystemArgument


@dataclass(frozen=True, slots=True)
class DownloadLanding:
    """The Tender folder a download's install records, the platform's folder in it, and the system it asks about.

    ``platform_folder`` bounds every folder the download creates. ``system`` is
    what the download's questions about its system name it by
    (``PlatformSystem.taken``); the install records none (#2223 D39).
    """

    tender_folder: str
    platform_folder: str
    system: SystemArgument
