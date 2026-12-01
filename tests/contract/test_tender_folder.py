"""Tender's folder over the real wire: the place, the drives, a choice and its refusals.

Drives the real ``Endpoints`` through the real ``bootstrap()``, with the real
resolver over a seeded RetroDECK where a ROM folder matters. A drive is a
folder under ``harness.drives_root`` that a test connects through
``harness.mounts``.
"""

from __future__ import annotations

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
                system="snes",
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
