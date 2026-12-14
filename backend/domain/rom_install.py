from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from domain._aggregate import cosmic_aggregate

if TYPE_CHECKING:
    from collections.abc import Mapping

    from domain.retrodeck_folders import FolderRefused


class InstallOrigin(StrEnum):
    """Where an install's file came from (GLOSSARY.md → Origin: downloaded / recognised)."""

    DOWNLOADED = "downloaded"
    RECOGNISED = "recognised"


@cosmic_aggregate
class RomInstall:
    """Where an installed ROM lives on disk and which file launches it."""

    rom_id: int
    file_path: str
    rom_dir: str | None
    platform_slug: str
    system: str | None
    installed_at: str
    origin: InstallOrigin
    fetched_size_bytes: int | None = None
    folder: str | None = None

    @classmethod
    def mark_installed(
        cls,
        *,
        rom_id: int,
        file_path: str,
        rom_dir: str | None,
        platform_slug: str,
        system: str | None,
        installed_at: str,
        origin: InstallOrigin,
        fetched_size_bytes: int | None = None,
        folder: str | None = None,
    ) -> RomInstall:
        """Raises ``ValueError`` for a ``rom_id`` or ``fetched_size_bytes`` of zero or less, and unless exactly one
        of ``folder`` and ``system`` is set, as a non-empty string."""
        if rom_id <= 0:
            raise ValueError("rom_id must be positive")
        if fetched_size_bytes is not None and fetched_size_bytes <= 0:
            raise ValueError("fetched_size_bytes must be positive")
        if folder == "" or system == "" or (folder is None) == (system is None):
            raise ValueError("exactly one of folder and system must be set")
        return cls(
            rom_id=rom_id,
            file_path=file_path,
            rom_dir=rom_dir,
            platform_slug=platform_slug,
            system=system,
            installed_at=installed_at,
            origin=origin,
            fetched_size_bytes=fetched_size_bytes,
            folder=folder,
        )

    def relocate(self, new_rom_dir: str | None, new_file_path: str) -> None:
        self.rom_dir = new_rom_dir
        self.file_path = new_file_path


@dataclass(frozen=True, slots=True)
class RemovalBounds[R: Exception]:
    """The folder a removal of each install stays inside, by ``rom_id``, or the refusal that stands in for it.

    ``whole`` is RetroDECK's refusal where it answered for every system at
    once and every install asked about lies in its folder, else ``None``.
    """

    by_rom_id: Mapping[int, str | R]
    whole: FolderRefused | None
