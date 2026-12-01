"""Tests for services/install_records.py — installs as one of the stores Tender's folder asks."""

from __future__ import annotations

import asyncio

from fakes.fake_download_queue_cleanup import FakeDownloadQueueCleanup
from fakes.fake_unit_of_work import FakeUnitOfWork, FakeUnitOfWorkFactory

from domain.rom import Rom
from domain.rom_install import InstallOrigin, RomInstall
from services.install_records import InstallRecords, InstallRecordsConfig

_HOME = "/home/deck/Tender"
_SD = "/run/media/deck/SD/Tender"


def _seed(uow: FakeUnitOfWork, rom_id: int, folder: str | None) -> None:
    with uow:
        uow.roms.save(
            Rom(
                rom_id=rom_id,
                platform_slug="snes",
                name=f"Game {rom_id}",
                fs_name=f"game_{rom_id}.sfc",
                shortcut_app_id=1000 + rom_id,
                last_synced_at="2026-01-01T00:00:00Z",
            )
        )
        uow.rom_installs.save(
            RomInstall.mark_installed(
                rom_id=rom_id,
                file_path=f"{folder or '/retrodeck/roms'}/snes/game_{rom_id}.sfc",
                rom_dir=None,
                platform_slug="snes",
                system="snes",
                installed_at="2026-01-01T00:00:00Z",
                origin=InstallOrigin.DOWNLOADED,
                folder=folder,
            )
        )


class _Rig:
    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        self.uow = FakeUnitOfWork()
        self.queue = FakeDownloadQueueCleanup()
        self.records = InstallRecords(
            config=InstallRecordsConfig(
                uow_factory=FakeUnitOfWorkFactory(self.uow), download_queue_cleanup=self.queue, loop=loop
            )
        )


async def test_the_folders_installs_lie_under_are_recorded_and_retrodecks_folder_is_not():
    rig = _Rig(asyncio.get_running_loop())
    _seed(rig.uow, 1, _HOME)
    _seed(rig.uow, 2, _SD)
    _seed(rig.uow, 3, None)

    assert rig.records.recorded_folders() == frozenset({_HOME, _SD})


async def test_forgetting_a_folder_drops_its_installs_and_their_queue_entries_and_nothing_else():
    rig = _Rig(asyncio.get_running_loop())
    _seed(rig.uow, 1, _SD)
    _seed(rig.uow, 2, _HOME)
    _seed(rig.uow, 3, None)

    await asyncio.to_thread(rig.records.forget_records_under, _SD)
    await asyncio.sleep(0)

    assert rig.uow.rom_installs.get(1) is None
    assert rig.uow.rom_installs.get(2) is not None
    assert rig.uow.rom_installs.get(3) is not None
    assert rig.uow.roms.get(1) is not None
    assert rig.queue.evicted == [1]
