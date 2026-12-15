"""Where one download lands in the library."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from domain.platform_system import SystemArgument


@dataclass(frozen=True, slots=True)
class DownloadLanding:
    """``platform_folder`` bounds every folder the download creates."""

    tender_folder: str
    platform_folder: str
    system: SystemArgument
