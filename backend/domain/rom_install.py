from __future__ import annotations

from enum import StrEnum

from domain._aggregate import cosmic_aggregate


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
    system: str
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
        system: str,
        installed_at: str,
        origin: InstallOrigin,
        fetched_size_bytes: int | None = None,
        folder: str | None = None,
    ) -> RomInstall:
        """A ``rom_id`` or ``fetched_size_bytes`` of zero or less, or an empty ``folder``, raises ``ValueError``."""
        if rom_id <= 0:
            raise ValueError("rom_id must be positive")
        if fetched_size_bytes is not None and fetched_size_bytes <= 0:
            raise ValueError("fetched_size_bytes must be positive")
        if folder == "":
            raise ValueError("folder must be None or a path")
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
        """Move the install to a new launch file and per-ROM directory.

        ``new_rom_dir`` stays ``None`` for a single-file ROM; a folder-backed
        ROM carries its relocated dedicated directory.
        """
        self.rom_dir = new_rom_dir
        self.file_path = new_file_path
