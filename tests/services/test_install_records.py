"""Tests for services/install_records.py — installs as one of the stores Tender's folder asks."""

from __future__ import annotations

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
                system="snes" if folder is None else None,
                installed_at="2026-01-01T00:00:00Z",
                origin=InstallOrigin.DOWNLOADED,
                folder=folder,
            )
        )


class _Rig:
    def __init__(self) -> None:
        self.uow = FakeUnitOfWork()
        self.forgotten: list[str] = []
        self.records = InstallRecords(
            config=InstallRecordsConfig(
                uow_factory=FakeUnitOfWorkFactory(self.uow), forget_downloads_under=lambda: self._forget
            )
        )

    def _forget(self, folder: str) -> None:
        self.forgotten.append(folder)


def test_the_folders_installs_lie_under_are_recorded_and_retrodecks_folder_is_not():
    rig = _Rig()
    _seed(rig.uow, 1, _HOME)
    _seed(rig.uow, 2, _SD)
    _seed(rig.uow, 3, None)

    assert rig.records.recorded_folders() == frozenset({_HOME, _SD})


def test_forgetting_a_folder_forgets_the_downloads_under_it():
    rig = _Rig()

    rig.records.forget_records_under(_SD)

    assert rig.forgotten == [_SD]
