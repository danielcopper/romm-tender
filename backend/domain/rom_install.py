"""RomInstall — the on-disk install record for a ROM on this device.

Created when a download completes or when Tender adopts the game's files it
found on the device (``origin``), removed on uninstall. References its Rom by
``rom_id``. Always carries the specific launch ``file_path``; ``rom_dir`` names
the dedicated per-ROM directory and is set for every game that lands in a
folder of its own (a game RomM holds as a folder, whatever a download fetches
of it, or a single zip unpacked into a folder) — it is ``None`` only for a game
RomM holds as one file, kept as it arrived, which lives as a bare file in the
shared system directory and owns no folder. The denormalized
``platform_slug``/``system`` let the home migration and the save answer read
this record without joining the registry. Whether that launch file starts is
not recorded: it is the resolver's answer, asked when it is read.
"""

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
        """Record a freshly downloaded ROM installed at ISO timestamp ``installed_at``.

        ``rom_dir`` is the dedicated per-ROM directory of a game that lands in a
        folder of its own, or ``None`` for a game RomM holds as one file, kept
        as it arrived. ``fetched_size_bytes`` is RomM's size of the files a
        download of the game fetches (an adoption records the same figure),
        ``None`` where it states none; a size of zero or less states nothing and
        raises ``ValueError``. ``folder`` is Tender's folder the install lies
        under, as the folder service gave it, or ``None`` where it lies under
        none; an empty one raises ``ValueError``.
        """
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
