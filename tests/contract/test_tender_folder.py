"""Tender's folder over the real wire: the place, the drives, a choice and its refusals.

Drives the real ``Endpoints`` through the real ``bootstrap()``, with the real
resolver over a seeded RetroDECK where a ROM folder matters. A drive is a
folder under ``harness.drives_root`` that a test connects through
``harness.mounts``.
"""

from __future__ import annotations

import hashlib
import os

from domain.rom_install import InstallOrigin, RomInstall

from ._seed import seed_retrodeck_marker, seed_rom


def _drive(harness, name: str, *, connected: bool = True) -> str:
    path = os.path.join(harness.drives_root, name)
    os.makedirs(path, exist_ok=True)
    if connected:
        harness.mounts.add(path)
    return path


async def test_the_folder_answers_its_default_place_and_the_connected_drives(harness):
    home = str(harness.tmp_path / "home")
    sd = _drive(harness, "SD")
    _drive(harness, "gone", connected=False)

    result = await harness.endpoints.get_tender_folder()

    assert result == {
        "place": home,
        "folder": os.path.join(home, "Tender"),
        "default": True,
        "condition": "folder_missing",
        "unreachable": None,
        "elsewhere": [],
        "drive": None,
        "home_free_bytes": result["home_free_bytes"],
        "drives_root": harness.drives_root,
        "drives": [
            {
                "name": "SD",
                "mount_point": sd,
                "kind": "drive",
                "folder": os.path.join(sd, "Tender"),
                "free_bytes": result["drives"][0]["free_bytes"],
            }
        ],
    }


async def test_choosing_a_drive_creates_the_folder_there_and_stores_the_choice(harness):
    sd = _drive(harness, "SD")

    result = await harness.endpoints.choose_tender_place(sd)

    assert result["folder"] == os.path.join(sd, "Tender")
    assert result["condition"] is None
    assert os.path.isfile(os.path.join(sd, "Tender", ".tender-folder"))
    assert harness.settings["tender_folder"] == {
        "place": sd,
        "mount_point": sd,
        "drive_kind": "drive",
        "drive_name": "SD",
    }
    assert result["drive"] == {"kind": "drive", "name": "SD", "mount_point": sd, "connected": True}


async def test_a_place_on_a_drive_that_is_not_connected_is_refused_in_the_canonical_shape(harness):
    result = await harness.endpoints.choose_tender_place(os.path.join(harness.drives_root, "SD", "Games"))

    assert result == {
        "success": False,
        "reason": "place_drive_not_mounted",
        "message": "The drive SD is not connected.",
        "drive": "SD",
    }
    assert "tender_folder" not in harness.settings


async def test_a_place_inside_retrodecks_rom_folder_is_refused_naming_the_source(harness):
    seed_retrodeck_marker(harness)
    os.makedirs(harness.roms_root, exist_ok=True)
    inside = os.path.join(harness.roms_root, "mine")

    result = await harness.endpoints.check_tender_place(inside)

    roms = os.path.realpath(harness.roms_root)
    assert result == {
        "success": False,
        "reason": "place_in_rom_folder",
        "message": f"{inside}/Tender lies inside retrodeck's ROM folder ({roms}). Choose a place outside it.",
        "path": f"{inside}/Tender",
        "source": "retrodeck",
        "folder": roms,
        "system": None,
    }


async def test_a_typed_place_is_asked_about_before_it_is_chosen(harness):
    result = await harness.endpoints.check_tender_place("~/Games/tender")

    home = str(harness.tmp_path / "home")
    assert result == {
        "place": os.path.join(home, "Games", "tender"),
        "folder": os.path.join(home, "Games", "tender", "Tender"),
        "tender_parent": os.path.join(home, "Games"),
        "existing": home,
        "missing": os.path.join("Games", "tender"),
    }


async def test_forgetting_a_folder_nothing_is_recorded_under_is_refused(harness):
    result = await harness.endpoints.forget_tender_folder_records("/run/media/deck/SD/Tender")

    assert result == {
        "success": False,
        "reason": "invalid_value",
        "message": "Tender has nothing recorded under /run/media/deck/SD/Tender any more.",
    }


def _library_install(harness, rom_id: int, folder: str) -> str:
    """A game downloaded into the library under *folder*, its file on disk; returns the file's path."""
    seed_rom(harness, rom_id, platform_slug="snes")
    file_path = os.path.join(folder, "roms", "snes", f"game-{rom_id}.sfc")
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    with open(file_path, "wb") as handle:
        handle.write(b"rom")
    with harness.uow_factory() as uow:
        uow.rom_installs.save(
            RomInstall.mark_installed(
                rom_id=rom_id,
                file_path=file_path,
                rom_dir=None,
                platform_slug="snes",
                system=None,
                installed_at="2026-01-01T00:00:00",
                origin=InstallOrigin.DOWNLOADED,
                folder=folder,
            )
        )
    return file_path


async def test_a_game_in_the_library_on_a_drive_that_is_gone_makes_the_folder_unreachable(harness):
    sd = _drive(harness, "SD")
    await harness.endpoints.choose_tender_place(sd)
    _library_install(harness, 7, os.path.join(sd, "Tender"))
    harness.mounts.discard(sd)

    result = await harness.endpoints.get_tender_folder()

    assert result["unreachable"] == "drive_not_mounted"


async def test_uninstalling_a_game_in_the_library_on_a_drive_that_is_gone_is_refused_in_the_canonical_shape(harness):
    sd = _drive(harness, "SD")
    await harness.endpoints.choose_tender_place(sd)
    folder = os.path.join(sd, "Tender")
    file_path = _library_install(harness, 7, folder)
    harness.mounts.discard(sd)

    result = await harness.endpoints.remove_rom(7)

    assert result == {
        "success": False,
        "reason": "folder_unreachable",
        "message": f"Tender's folder at {folder} cannot be reached: the drive is not connected.",
        "folder": folder,
        "state": "drive_not_mounted",
    }
    assert os.path.isfile(file_path)


def _serve_a_game(harness, rom_id: int) -> None:
    harness.romm.roms[rom_id] = {
        "id": rom_id,
        "name": "Golden Sun",
        "fs_name": "golden-sun.gba",
        "fs_size_bytes": 8,
        "platform_slug": "gba",
        "platform_fs_slug": "gba",
        "platform_name": "Game Boy Advance",
    }
    harness.romm.download_payloads[f"rom:{rom_id}:golden-sun.gba"] = b"GBAROM!!"
    seed_rom(harness, rom_id, platform_slug="gba")


async def test_a_download_while_the_folder_cannot_be_reached_is_refused_and_creates_nothing(harness):
    sd = _drive(harness, "SD")
    await harness.endpoints.choose_tender_place(sd)
    harness.mounts.discard(sd)
    _serve_a_game(harness, 5)
    before = sorted(os.listdir(sd))

    result = await harness.endpoints.start_download(5, False, None, None, False)

    assert (result["success"], result["reason"], result["state"]) == (False, "folder_unreachable", "drive_not_mounted")
    assert sorted(os.listdir(sd)) == before
    assert harness.endpoints.get_download_queue() == {"downloads": []}
    with harness.uow_factory() as uow:
        assert uow.rom_installs.get(5) is None


async def test_a_download_while_a_folder_with_games_in_it_cannot_be_reached_is_refused(harness):
    sd = _drive(harness, "SD")
    await harness.endpoints.choose_tender_place(sd)
    _library_install(harness, 7, os.path.join(sd, "Tender"))
    harness.mounts.discard(sd)
    _serve_a_game(harness, 5)

    result = await harness.endpoints.start_download(5, False, None, None, False)

    assert (result["success"], result["reason"], result["state"]) == (False, "folder_unreachable", "drive_not_mounted")
    assert not os.path.exists(os.path.join(sd, "Tender", "roms", "gba"))


async def test_starting_a_game_in_the_library_on_a_drive_that_is_gone_is_refused(harness):
    sd = _drive(harness, "SD")
    await harness.endpoints.choose_tender_place(sd)
    _library_install(harness, 7, os.path.join(sd, "Tender"))
    harness.mounts.discard(sd)

    result = await harness.endpoints.prepare_game_start(7)

    assert (result["success"], result["reason"], result["state"]) == (False, "folder_unreachable", "drive_not_mounted")


async def test_a_game_in_a_folder_the_settings_no_longer_name_passes_the_folder_rule_while_it_can_be_reached(harness):
    sd = _drive(harness, "SD")
    await harness.endpoints.choose_tender_place(sd)
    _library_install(harness, 7, os.path.join(sd, "Tender"))
    harness.settings.pop("tender_folder")

    result = await harness.endpoints.prepare_game_start(7)

    assert (result["success"], result["reason"]) == (False, "cannot_start")
    assert result["start"]["state"] == "no_entry"


async def test_choosing_a_place_while_a_download_is_paused_is_refused_and_keeps_the_folder(harness):
    home_folder = os.path.join(str(harness.tmp_path / "home"), "Tender")
    sd = _drive(harness, "SD")
    harness.app.services.download_service._queue.enqueue(
        7,
        {
            "rom_id": 7,
            "rom_name": "Paused",
            "platform_name": "N64",
            "file_name": "game.z64",
            "status": "paused",
            "progress": 0.5,
            "bytes_downloaded": 500,
            "total_bytes": 1000,
            "resumable": True,
        },
    )

    result = await harness.endpoints.choose_tender_place(sd)
    state = await harness.endpoints.get_tender_folder()

    assert result == {
        "success": False,
        "reason": "download_in_progress",
        "message": "A download is queued, running or paused. Let it finish or cancel it, then choose the place again.",
    }
    assert state["folder"] == home_folder
    assert not os.path.exists(os.path.join(sd, "Tender"))


async def test_forgetting_the_folder_forgets_the_games_in_it_and_deletes_no_file(harness):
    sd = _drive(harness, "SD")
    await harness.endpoints.choose_tender_place(sd)
    folder = os.path.join(sd, "Tender")
    file_path = _library_install(harness, 7, folder)
    harness.mounts.discard(sd)

    result = await harness.endpoints.forget_tender_folder_records(folder)

    assert result["unreachable"] is None
    with harness.uow_factory() as uow:
        assert uow.rom_installs.get(7) is None
        assert uow.roms.get(7) is not None
    assert os.path.isfile(file_path)


async def test_a_bios_file_recorded_under_another_folder_than_the_settings_name_is_neither_deleted_nor_replaced(
    harness,
):
    harness.romm.seed_firmware(
        "dc",
        {"id": 1, "file_name": "dc_boot.bin", "file_size_bytes": 8, "md5_hash": hashlib.md5(b"bootbios").hexdigest()},
    )
    harness.romm.download_payloads["firmware:1:dc_boot.bin"] = b"bootbios"
    await harness.endpoints.download_platform_firmware_file("dc", "dc", "dc_boot.bin")
    with harness.uow_factory() as uow:
        record = uow.firmware_store.get("dc", "dc_boot.bin")
    assert record is not None
    stored = os.path.join(record.folder, "bios", "dc", "dc_boot.bin")
    sd = _drive(harness, "SD")
    await harness.endpoints.choose_tender_place(sd)
    why = (
        f"Tender's files are recorded under {record.folder}, but the settings name {os.path.join(sd, 'Tender')} "
        "as Tender's folder."
    )

    deleted = await harness.endpoints.delete_bios_file("dc", "dc", "dc_boot.bin")
    downloaded = await harness.endpoints.download_platform_firmware_file("dc", "dc", "dc_boot.bin")

    assert deleted == {
        "success": False,
        "reason": "folder_unreachable",
        "message": why,
        "folder": record.folder,
        "state": "folder_not_current",
    }
    assert downloaded == {
        "success": False,
        "reason": "folder_unreachable",
        "message": why,
        "folder": record.folder,
        "state": "folder_not_current",
    }
    assert os.path.isfile(stored)
    assert not os.path.exists(os.path.join(sd, "Tender", "bios"))
