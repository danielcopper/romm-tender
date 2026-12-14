"""Tests for services/install_bounds.py — which folder bounds a removal, and what holds a change to an install back."""

from __future__ import annotations

from fakes.fake_retrodeck_folders import FakeRetroDeckFolders
from fakes.fake_unit_of_work import FakeUnitOfWork, FakeUnitOfWorkFactory

from domain.retrodeck_folders import FolderRefused, no_rom_folder
from domain.rom import Rom
from domain.rom_install import InstallOrigin, RemovalBounds, RomInstall
from lib.errors import Refused
from services.install_bounds import InstallBounds, InstallBoundsConfig

_WHOLE = FolderRefused("retrodeck_not_installed", "RetroDECK is not installed.")


class _Rig:
    def __init__(self, tmp_path, *, retrodeck: FakeRetroDeckFolders | None = None, waiting: bool = False) -> None:
        self.tender = tmp_path / "Tender"
        self.asked: list[str] = []
        self.uow = FakeUnitOfWork()
        self.refusal = Refused("folder_unreachable", "Tender's folder cannot be reached.") if waiting else None

        def records_refusal(folder: str) -> Refused | None:
            self.asked.append(folder)
            return self.refusal

        self.bounds = InstallBounds(
            config=InstallBoundsConfig(
                retrodeck_folders=retrodeck or FakeRetroDeckFolders(roms="/retrodeck/roms"),
                records_refusal=records_refusal,
                uow_factory=FakeUnitOfWorkFactory(self.uow),
            )
        )

    def install(self, rom_id: int, *, in_library: bool, platform_folder: str = "snes") -> RomInstall:
        with self.uow:
            self.uow.roms.save(
                Rom(
                    rom_id=rom_id,
                    platform_slug="snes",
                    name=f"Game {rom_id}",
                    fs_name=f"game_{rom_id}.sfc",
                    shortcut_app_id=None,
                    last_synced_at="2026-01-01T00:00:00Z",
                    platform_fs_slug=platform_folder,
                )
            )
        place = self.tender / "roms" / "snes" if in_library else "/retrodeck/roms/snes"
        return RomInstall.mark_installed(
            rom_id=rom_id,
            file_path=f"{place}/game_{rom_id}.sfc",
            rom_dir=None,
            platform_slug="snes",
            system=None if in_library else "snes",
            installed_at="2026-01-01T00:00:00Z",
            origin=InstallOrigin.DOWNLOADED,
            folder=str(self.tender) if in_library else None,
        )


def test_each_install_is_bounded_by_its_own_folder(tmp_path):
    rig = _Rig(tmp_path)
    library, retrodeck = rig.install(1, in_library=True), rig.install(2, in_library=False)

    assert rig.bounds.bounds([library, retrodeck]) == RemovalBounds(
        by_rom_id={1: str(tmp_path / "Tender" / "roms" / "snes"), 2: "/retrodeck/roms/snes"}, whole=None
    )


def test_a_library_install_is_bounded_while_retrodecks_folders_are_refused(tmp_path):
    rig = _Rig(tmp_path, retrodeck=FakeRetroDeckFolders(refusal=_WHOLE))

    assert rig.bounds.bounds([rig.install(1, in_library=True)]) == RemovalBounds(
        by_rom_id={1: str(tmp_path / "Tender" / "roms" / "snes")}, whole=None
    )


def test_retrodecks_refusal_stands_only_for_the_installs_in_its_folder(tmp_path):
    rig = _Rig(tmp_path, retrodeck=FakeRetroDeckFolders(refusal=_WHOLE))

    assert rig.bounds.bounds(
        [rig.install(1, in_library=True), rig.install(2, in_library=False), rig.install(3, in_library=False)]
    ) == RemovalBounds(by_rom_id={1: str(tmp_path / "Tender" / "roms" / "snes"), 2: _WHOLE, 3: _WHOLE}, whole=None)


def test_retrodecks_refusal_stands_whole_where_every_install_lies_in_its_folder(tmp_path):
    rig = _Rig(tmp_path, retrodeck=FakeRetroDeckFolders(refusal=_WHOLE))

    assert rig.bounds.bounds([rig.install(2, in_library=False), rig.install(3, in_library=False)]) == RemovalBounds(
        by_rom_id={2: _WHOLE, 3: _WHOLE}, whole=_WHOLE
    )


def test_one_systems_refusal_never_stands_whole(tmp_path):
    refused = no_rom_folder("snes")
    rig = _Rig(tmp_path, retrodeck=FakeRetroDeckFolders(roms="/retrodeck/roms", system_refusals={"snes": refused}))

    assert rig.bounds.bounds([rig.install(2, in_library=False), rig.install(3, in_library=False)]) == RemovalBounds(
        by_rom_id={2: refused, 3: refused}, whole=None
    )


def test_an_install_in_retrodecks_folder_never_asks_tenders_folder(tmp_path):
    rig = _Rig(tmp_path, waiting=True)
    install = rig.install(2, in_library=False)

    assert rig.bounds.refusal(install) is None
    assert rig.bounds.bounds([install]).by_rom_id == {2: "/retrodeck/roms/snes"}
    assert rig.asked == []


def test_a_library_install_waits_with_its_folders_refusal(tmp_path):
    rig = _Rig(tmp_path, waiting=True)
    install = rig.install(1, in_library=True)

    assert rig.bounds.refusal(install) is rig.refusal
    assert rig.bounds.bounds([install]).by_rom_id == {1: rig.refusal}
    assert rig.asked == [str(tmp_path / "Tender"), str(tmp_path / "Tender")]


def test_a_platform_folder_no_path_can_hold_refuses_its_install(tmp_path):
    rig = _Rig(tmp_path)

    bound = rig.bounds.bounds([rig.install(1, in_library=True, platform_folder="sn\x00es")]).by_rom_id[1]

    assert isinstance(bound, Refused)
    assert bound.reason == "path_traversal"
