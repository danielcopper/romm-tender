"""Tests for LeftoverTmpCleanupService — the start-up removal of partial transfer files."""

import logging
import os

import pytest
from fakes.fake_download_file_store import FakeDownloadFileStore
from fakes.fake_retrodeck_folders import FakeRetroDeckFolders

from adapters.download_file import DownloadFileAdapter
from adapters.tender_folder import TenderFolderAdapter
from services.leftover_tmp_cleanup import LeftoverTmpCleanupService, LeftoverTmpCleanupServiceConfig


def _service(logger, retrodeck_folders, file_store=None, *, home=None) -> LeftoverTmpCleanupService:
    return LeftoverTmpCleanupService(
        config=LeftoverTmpCleanupServiceConfig(
            logger=logger,
            download_file_store=file_store if file_store is not None else DownloadFileAdapter(),
            retrodeck_folders=retrodeck_folders,
            tender_folder=TenderFolderAdapter(settings={}, user_home=str(home or "/nonexistent-home")),
        )
    )


def _paths_under(tmp_path) -> FakeRetroDeckFolders:
    return FakeRetroDeckFolders(
        roms=str(tmp_path / "retrodeck" / "roms"),
        bios=str(tmp_path / "retrodeck" / "bios"),
    )


class TestCleanupLeftoverTmpFiles:
    def test_removes_tmp_file(self, logger, tmp_path):
        service = _service(logger, _paths_under(tmp_path))

        system_dir = tmp_path / "retrodeck" / "roms" / "n64"
        system_dir.mkdir(parents=True)
        tmp_file = system_dir / "zelda.z64.tender-partial"
        tmp_file.write_text("partial download")

        service.cleanup_leftover_tmp_files()
        assert not tmp_file.exists()

    def test_removes_zip_tmp_file(self, logger, tmp_path):
        service = _service(logger, _paths_under(tmp_path))

        system_dir = tmp_path / "retrodeck" / "roms" / "psx"
        system_dir.mkdir(parents=True)
        tmp_file = system_dir / "game.zip.tender-partial"
        tmp_file.write_text("partial zip")

        service.cleanup_leftover_tmp_files()
        assert not tmp_file.exists()

    def test_keeps_real_rom_files(self, logger, tmp_path):
        service = _service(logger, _paths_under(tmp_path))

        system_dir = tmp_path / "retrodeck" / "roms" / "n64"
        system_dir.mkdir(parents=True)
        real_rom = system_dir / "zelda.z64"
        real_rom.write_text("real rom")
        bin_file = system_dir / "game.bin"
        bin_file.write_text("real bin")
        cue_file = system_dir / "game.cue"
        cue_file.write_text("real cue")

        service.cleanup_leftover_tmp_files()
        assert real_rom.exists()
        assert bin_file.exists()
        assert cue_file.exists()

    def test_removes_a_bios_tmp_from_the_firmware_store(self, logger, tmp_path):
        service = _service(logger, _paths_under(tmp_path), home=tmp_path)

        store_dir = tmp_path / "Tender" / "bios" / "dc"
        store_dir.mkdir(parents=True)
        tmp_file = store_dir / "dc_boot.bin.tender-partial"
        tmp_file.write_text("partial bios")

        service.cleanup_leftover_tmp_files()
        assert not tmp_file.exists()

    def test_leaves_a_partial_in_retrodecks_bios_folder_which_no_download_writes_into(self, logger, tmp_path):
        service = _service(logger, _paths_under(tmp_path), home=tmp_path)

        bios_dir = tmp_path / "retrodeck" / "bios" / "dc"
        bios_dir.mkdir(parents=True)
        tmp_file = bios_dir / "dc_boot.bin.tender-partial"
        tmp_file.write_text("someone else's partial")

        service.cleanup_leftover_tmp_files()
        assert tmp_file.exists()

    @pytest.mark.parametrize(
        "place",
        [
            "retrodeck/roms/n64/zelda.z64.tmp",
            "retrodeck/roms/n64/zelda.zip.tmp",
            "retrodeck/roms/ps3/Game.ps3/PS3_GAME/USRDIR/cache.tmp",
            "Tender/bios/dc/dc_boot.bin.tmp",
        ],
        ids=["beside a game", "a zip's beside a game", "inside a game", "in the firmware store"],
    )
    def test_leaves_a_foreign_tmp(self, logger, tmp_path, place):
        service = _service(logger, _paths_under(tmp_path), home=tmp_path)
        foreign = tmp_path / place
        foreign.parent.mkdir(parents=True)
        foreign.write_text("the game's own")
        partial = foreign.with_name("half.tender-partial")
        partial.write_text("a stopped download")

        service.cleanup_leftover_tmp_files()

        assert foreign.read_text() == "the game's own"
        assert not partial.exists()

    def test_no_roms_dir_no_crash(self, logger, tmp_path):
        service = _service(logger, _paths_under(tmp_path))
        # No retrodeck/roms directory exists — should not crash
        service.cleanup_leftover_tmp_files()

    def test_handles_permission_error(self, tmp_path, caplog, logger):
        # Stage a virtual tmp file via the fake adapter so the service can
        # discover it via walk_files_matching_suffixes; the fake's
        # ``remove_failures`` set makes the subsequent remove raise OSError.
        roms_base = str(tmp_path / "retrodeck" / "roms")
        bios_base = str(tmp_path / "retrodeck" / "bios")
        tmp_file_path = os.path.join(roms_base, "n64", "zelda.z64.tender-partial")

        fake = FakeDownloadFileStore()
        fake.make_dirs(roms_base)
        fake.make_dirs(bios_base)
        fake.files[tmp_file_path] = b"partial"
        fake.remove_failures.add(tmp_file_path)
        service = _service(logger, _paths_under(tmp_path), fake)

        with caplog.at_level(logging.WARNING, logger=logger.name):
            service.cleanup_leftover_tmp_files()

        # Per-file warning must be emitted.
        assert any(
            "Failed to remove partial file" in rec.message and tmp_file_path in rec.message for rec in caplog.records
        ), f"expected warning about {tmp_file_path}, got {[r.message for r in caplog.records]}"
        # File still present in fake — service swallowed the OSError.
        assert tmp_file_path in fake.files


class TestCleanupLeftoverTmpFilesNoRetrodeckPaths:
    """Tests for cleanup_leftover_tmp_files when retrodeck paths resolve to empty.

    Covers the early return inside _clean_tmp_files where RetroDECK names
    no ROM root and no BIOS folder. Service must not walk an empty path.
    """

    def test_no_rom_root_and_no_bios_folder_skip_walk(self, logger):
        fake = FakeDownloadFileStore()
        # RetroDECK's folders present but naming neither root — the service
        # must early-return on each branch.
        service = _service(logger, FakeRetroDeckFolders(roms="", bios=""), fake)

        service.cleanup_leftover_tmp_files()

        assert fake.walk_calls == []
