"""Unit tests for the ``RomInstall`` aggregate."""

from __future__ import annotations

import pytest

from domain.rom_install import InstallOrigin, RomInstall


class TestMarkInstalled:
    def test_sets_all_fields_multi_file(self):
        install = RomInstall.mark_installed(
            rom_id=42,
            file_path="/roms/psx/FF7/FF7.m3u",
            rom_dir="/roms/psx/FF7",
            platform_slug="psx",
            system="psx",
            installed_at="2026-05-28T10:00:00",
            origin=InstallOrigin.DOWNLOADED,
        )
        assert install.rom_id == 42
        assert install.file_path == "/roms/psx/FF7/FF7.m3u"
        assert install.rom_dir == "/roms/psx/FF7"
        assert install.platform_slug == "psx"
        assert install.system == "psx"
        assert install.installed_at == "2026-05-28T10:00:00"

    def test_single_file_has_no_rom_dir(self):
        """A single-file ROM owns no folder — ``rom_dir`` is ``None``."""
        install = RomInstall.mark_installed(
            rom_id=7,
            file_path="/roms/snes/Super Metroid.sfc",
            rom_dir=None,
            platform_slug="snes",
            system="snes",
            installed_at="2026-05-28T10:00:00",
            origin=InstallOrigin.DOWNLOADED,
        )
        assert install.file_path == "/roms/snes/Super Metroid.sfc"
        assert install.rom_dir is None

    def test_non_positive_rom_id_raises(self):
        with pytest.raises(ValueError, match="rom_id must be positive"):
            RomInstall.mark_installed(
                rom_id=0,
                file_path="/x",
                rom_dir=None,
                platform_slug="snes",
                system="snes",
                installed_at="2026-05-28T10:00:00",
                origin=InstallOrigin.DOWNLOADED,
            )


class TestRelocate:
    def test_updates_both_rom_dir_and_file_path(self):
        """A folder-backed ROM relocates its dedicated directory and launch file."""
        install = RomInstall.mark_installed(
            rom_id=1,
            file_path="/old/dir/game.iso",
            rom_dir="/old/dir",
            platform_slug="ps",
            system="psx",
            installed_at="2026-05-28T10:00:00",
            origin=InstallOrigin.DOWNLOADED,
        )
        install.relocate("/new/dir", "/new/dir/game.iso")
        assert install.rom_dir == "/new/dir"
        assert install.file_path == "/new/dir/game.iso"

    def test_single_file_relocates_with_none_rom_dir(self):
        """A single-file ROM relocates its launch file and keeps ``rom_dir`` ``None``."""
        install = RomInstall.mark_installed(
            rom_id=2,
            file_path="/old/roms/n64/zelda.z64",
            rom_dir=None,
            platform_slug="n64",
            system="n64",
            installed_at="2026-05-28T10:00:00",
            origin=InstallOrigin.DOWNLOADED,
        )
        install.relocate(None, "/new/roms/n64/zelda.z64")
        assert install.rom_dir is None
        assert install.file_path == "/new/roms/n64/zelda.z64"


class TestTheFetchedSize:
    def test_an_install_records_the_size_it_fetched(self):
        install = RomInstall.mark_installed(
            rom_id=1,
            file_path="/r/g",
            rom_dir=None,
            platform_slug="gc",
            system="gc",
            installed_at="t",
            origin=InstallOrigin.DOWNLOADED,
            fetched_size_bytes=7,
        )
        assert install.fetched_size_bytes == 7

    def test_a_size_that_states_nothing_is_refused(self):
        with pytest.raises(ValueError, match="fetched_size_bytes"):
            RomInstall.mark_installed(
                rom_id=1,
                file_path="/r/g",
                rom_dir=None,
                platform_slug="gc",
                system="gc",
                installed_at="t",
                origin=InstallOrigin.DOWNLOADED,
                fetched_size_bytes=0,
            )


class TestOriginAndFolder:
    @pytest.mark.parametrize("origin", list(InstallOrigin))
    def test_an_install_records_its_origin(self, origin: InstallOrigin):
        install = RomInstall.mark_installed(
            rom_id=1,
            file_path="/r/g",
            rom_dir=None,
            platform_slug="gc",
            system="gc",
            installed_at="t",
            origin=origin,
        )
        assert install.origin is origin

    def test_an_install_lies_under_no_tender_folder_unless_one_is_given(self):
        install = RomInstall.mark_installed(
            rom_id=1,
            file_path="/r/g",
            rom_dir=None,
            platform_slug="gc",
            system="gc",
            installed_at="t",
            origin=InstallOrigin.DOWNLOADED,
        )
        assert install.folder is None

    def test_an_install_records_the_tender_folder_it_lies_under(self):
        install = RomInstall.mark_installed(
            rom_id=1,
            file_path="/home/deck/Tender/roms/gc/g.rvz",
            rom_dir=None,
            platform_slug="gc",
            system=None,
            installed_at="t",
            origin=InstallOrigin.DOWNLOADED,
            folder="/home/deck/Tender",
        )
        assert install.folder == "/home/deck/Tender"

    def test_an_empty_folder_is_refused(self):
        with pytest.raises(ValueError, match="folder"):
            RomInstall.mark_installed(
                rom_id=1,
                file_path="/r/g",
                rom_dir=None,
                platform_slug="gc",
                system="gc",
                installed_at="t",
                origin=InstallOrigin.DOWNLOADED,
                folder="",
            )

    @pytest.mark.parametrize(
        ("folder", "system"),
        [
            pytest.param("/home/deck/Tender", "gc", id="both"),
            pytest.param(None, None, id="neither"),
            pytest.param(None, "", id="an empty system"),
            pytest.param("", None, id="an empty folder alone"),
        ],
    )
    def test_an_install_records_exactly_one_of_a_folder_and_a_system(self, folder: str | None, system: str | None):
        with pytest.raises(ValueError, match="exactly one of folder and system"):
            RomInstall.mark_installed(
                rom_id=1,
                file_path="/r/g",
                rom_dir=None,
                platform_slug="gc",
                system=system,
                installed_at="t",
                origin=InstallOrigin.DOWNLOADED,
                folder=folder,
            )

    def test_relocating_keeps_the_origin_and_the_folder(self):
        install = RomInstall.mark_installed(
            rom_id=1,
            file_path="/old/g",
            rom_dir=None,
            platform_slug="gc",
            system=None,
            installed_at="t",
            origin=InstallOrigin.RECOGNISED,
            folder="/home/deck/Tender",
        )
        install.relocate(None, "/new/g")
        assert (install.origin, install.folder) == (InstallOrigin.RECOGNISED, "/home/deck/Tender")
