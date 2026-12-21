"""RomInstallRecorder — the one writer of an install record.

Owns the step between "the ROM's files are in place" and "Tender knows them":
the ``rom_installs`` upsert. Nothing about the start is written here: the
shortcut carries its appId, and each start asks for the command with the
install it finds.

Both routes to an installed ROM go through here — a completed download and an
adoption of content Tender did not download — so the row an adoption produces
is derived by exactly the rules a download's is (ADR-0028), not by a second
implementation free to drift.

Every method is synchronous and opens its own short write Unit of Work
(ADR-0006); callers on the event loop offload via ``loop.run_in_executor``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from domain.game_files import download_size_bytes
from domain.rom_install import InstallOrigin, RomInstall

if TYPE_CHECKING:
    from collections.abc import Callable

    from services.protocols import Clock, UnitOfWorkFactory


@dataclass(frozen=True)
class RomInstallRecorderConfig:
    """Frozen wiring bundle handed to ``RomInstallRecorder.__init__``."""

    clock: Clock
    uow_factory: UnitOfWorkFactory


class RomInstallRecorder:
    """Writes the ``rom_installs`` row an install is."""

    def __init__(self, *, config: RomInstallRecorderConfig) -> None:
        self._clock = config.clock
        self._uow_factory = config.uow_factory

    def do_record_install(
        self,
        *,
        rom_id: int,
        rom_detail: dict[str, Any],
        file_path: str,
        rom_dir: str | None,
        system: str | None,
        origin: InstallOrigin,
        cleanup: Callable[[], None],
        folder: str | None = None,
    ) -> tuple[str | None, str | None]:
        """Upsert the install alone in a short write UoW (ADR-0006).

        Called after the filesystem work, outside any transaction. If the
        aggregate rejects the RomM data (non-positive ``rom_id``), nothing is
        persisted, *cleanup* runs and the error message is returned.
        """
        try:
            install = RomInstall.mark_installed(
                rom_id=int(rom_id),
                file_path=file_path,
                rom_dir=rom_dir,
                platform_slug=rom_detail.get("platform_slug", ""),
                system=system,
                installed_at=self._clock.now().isoformat(),
                origin=origin,
                fetched_size_bytes=_stated(download_size_bytes(rom_detail)),
                folder=folder,
            )
        except ValueError as e:
            cleanup()
            return None, f"Invalid install metadata: {e}"

        with self._uow_factory() as uow:
            uow.rom_installs.save(install)
        return file_path, None


def _stated(size: int) -> int | None:
    """*size*, or ``None`` where it states nothing (zero or less)."""
    return size if size > 0 else None
