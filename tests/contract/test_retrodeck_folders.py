"""Contract: every folder Tender uses in RetroDECK is the real resolver's answer, over a seeded RetroDECK.

Driven through the real endpoints and the real ``RetroDeckFoldersAdapter`` over a
RetroDECK laid down under the harness home — marker, ES-DE's ROM folder setting,
deploy. The four findings that leave RetroDECK's roots assumed are each produced
the way the resolver meets them, and under every one a press that would
adopt, delete or clean up in a root the resolver only assumed is refused and
leaves the folders as they were — as every press is where detecting the
sources, or asking the resolver about RetroDECK's roots, raised. A game's
download lands in Tender's library, so none of them refuses it.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
from typing import TYPE_CHECKING, Any

import pytest
from _vendor.atlas.installations import RetroDeck

from domain.bios_file import BiosFile
from domain.rom_install import InstallOrigin, RomInstall

from ._seed import _retrodeck_marker_path, seed_es_systems, seed_install, seed_retrodeck_not_set_up, seed_rom

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

_ROM_ID = 7


def _marker_missing(harness) -> None:
    # The marker is what detection found RetroDECK by, and it is gone by the
    # time the folders are asked: every answer is the handle's live reading.
    seed_es_systems(harness)
    sources = harness.app.services.rom_adoption_service._retrodeck_folders._sources
    reading = sources.read()
    os.remove(_retrodeck_marker_path(harness))
    sources.read = lambda: reading


def _marker_unreadable(harness) -> None:
    seed_es_systems(harness)
    marker = _retrodeck_marker_path(harness)
    os.remove(marker)
    os.makedirs(marker)


def _marker_invalid(harness) -> None:
    seed_es_systems(harness)
    with open(_retrodeck_marker_path(harness), "w") as f:
        f.write("not json")


def _not_set_up(harness) -> None:
    seed_retrodeck_not_set_up(harness)


_FINDINGS = [
    ("marker-missing", _marker_missing),
    ("marker-unreadable", _marker_unreadable),
    ("marker-invalid", _marker_invalid),
    ("not-set-up", _not_set_up),
]


def _write(path: str, data: bytes = b"x") -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return path


def _assert_refused_for(result: dict[str, Any], code: str) -> None:
    assert result["success"] is False
    assert result["reason"] == "retrodeck_finding"
    assert result["finding"]["code"] == code


def _seed_what_a_press_would_touch(harness) -> list[str]:
    """An installed game, a leftover partial download, a BIOS file and its leftover, and a game and BIOS to download.

    Answers the paths of what lies on disk, which a refused press must leave.
    """
    installed = _write(seed_install(harness, _ROM_ID))
    leftover = _write(os.path.join(harness.roms_root, "gba", "half.gba.tmp"))
    bios = _write(os.path.join(harness.retrodeck_home, "bios", "dc", "dc_boot.bin"))
    bios_leftover = _write(os.path.join(harness.retrodeck_home, "bios", "dc", "dc_flash.bin.tmp"))
    with harness.uow_factory() as uow:
        uow.bios_files.save(
            BiosFile.mark_downloaded(
                platform_folder="dc",
                file_name="dc_boot.bin",
                file_path=bios,
                downloaded_at="2026-01-01T00:00:00",
                firmware_id=1,
            )
        )
    harness.romm.roms[8] = {
        "id": 8,
        "name": "Other",
        "fs_name": "other.gba",
        "fs_size_bytes": 1,
        "platform_slug": "gba",
        "platform_fs_slug": "gba",
        "platform_name": "GBA",
    }
    harness.romm.seed_firmware(
        "dc", {"id": 1, "file_name": "dc_boot.bin", "file_size_bytes": 0, "md5_hash": hashlib.md5(b"").hexdigest()}
    )
    return [installed, leftover, bios, bios_leftover]


def _other_copy(harness) -> str:
    return os.path.join(harness.roms_root, "gba", "other.gba")


_PRESSES: dict[str, Callable[[Any], Awaitable[dict[str, Any]]]] = {
    "start_download": lambda harness: harness.endpoints.start_download(8),
    "adopt_existing_rom": lambda harness: harness.endpoints.adopt_existing_rom(8, _other_copy(harness), None),
    "download_platform_firmware_file": lambda harness: harness.endpoints.download_platform_firmware_file(
        "dc", "dc", "dc_boot.bin"
    ),
    "download_all_firmware": lambda harness: harness.endpoints.download_all_firmware("dc", "dc", None),
    "remove_rom": lambda harness: harness.endpoints.remove_rom(_ROM_ID),
    "uninstall_all_roms": lambda harness: harness.endpoints.uninstall_all_roms(),
    "delete_platform_bios": lambda harness: harness.endpoints.delete_platform_bios("dc", "dc"),
    "start_prune": lambda harness: harness.endpoints.start_prune({"confirmed": True}),
}


# The BIOS presses, which RetroDECK's folders never refuse: a download lands in
# Tender's firmware store, and a delete leaves a file under a folder it may not
# touch where it is and says so. A game's download lands in Tender's library.
_BIOS_PRESSES = ("download_platform_firmware_file", "download_all_firmware", "delete_platform_bios")
_LIBRARY_PRESSES = ("start_download",)
_FOLDER_PRESSES = [name for name in _PRESSES if name not in (*_BIOS_PRESSES, *_LIBRARY_PRESSES)]

# What a marker finding refuses: the presses that need the saves root, which the
# resolver then only assumed. ES-DE's ROM folder is read from ES-DE's own
# settings, so the game presses go on.
_REFUSED_UNDER_A_MARKER = ("start_prune",)


@pytest.mark.parametrize(("code", "make"), _FINDINGS)
async def test_under_the_finding_nothing_is_downloaded_deleted_or_cleaned_up_there(harness, code, make):
    # What would be touched lies where the resolver's assumed roots point, so a
    # refusal here is the rule's, not a missing folder's.
    on_disk = _seed_what_a_press_would_touch(harness)
    make(harness)
    before = sorted(os.walk(harness.retrodeck_home))
    refused = _FOLDER_PRESSES if code == "not-set-up" else list(_REFUSED_UNDER_A_MARKER)

    presses = {name: await _PRESSES[name](harness) for name in refused}
    bios_presses = {name: await _PRESSES[name](harness) for name in _BIOS_PRESSES}
    if code == "not-set-up":
        harness.app.services.leftover_tmp_cleanup_service.cleanup_leftover_tmp_files()

    for name, result in presses.items():
        assert result["success"] is False, name
        _assert_refused_for(result, code)
    for name, result in bios_presses.items():
        assert result["success"] is True, name
    assert sorted(os.walk(harness.retrodeck_home)) == before
    assert all(os.path.exists(path) for path in on_disk)


def _raises(*_args: object) -> None:
    raise RuntimeError("the resolver failed")


_UNANSWERED = "RetroDECK's folders could not be established, so Tender uses and removes none of the copies in them."
# RetroDECK's four roots, asked together up front in one question: a raise
# leaves none of its folders established.
_ROOT_QUESTIONS = ["roots"]


def _detection_raises(harness) -> None:
    harness.app.services.rom_adoption_service._retrodeck_folders._sources._detect = _raises


async def _drain_background_tasks() -> None:
    for _ in range(6):
        pending = [t for t in asyncio.all_tasks() if t is not asyncio.current_task() and not t.done()]
        if not pending:
            return
        await asyncio.gather(*pending, return_exceptions=True)


async def _assert_the_download_lands_in_the_library(harness) -> None:
    """The game seeded to download comes down into Tender's library, and nothing is written in RetroDECK's folder."""
    seed_rom(harness, 8, platform_slug="gba")
    harness.romm.download_payloads["rom:8:other.gba"] = b"x"
    before = sorted(os.walk(harness.retrodeck_home)) if os.path.exists(harness.retrodeck_home) else None

    result = await harness.endpoints.start_download(8)
    await _drain_background_tasks()

    library = os.path.join(harness.app.services.tender_folder_service.do_prepare_for_write(), "roms", "gba")
    assert result["success"] is True, result
    assert harness.endpoints.get_installed_rom(8)["file_path"] == os.path.join(library, "other.gba")
    with open(os.path.join(library, "other.gba"), "rb") as f:
        assert f.read() == b"x"
    after = sorted(os.walk(harness.retrodeck_home)) if os.path.exists(harness.retrodeck_home) else None
    assert after == before


@pytest.mark.parametrize(("code", "make"), _FINDINGS)
async def test_under_the_finding_a_game_still_downloads_into_the_library(harness, code, make):
    _seed_what_a_press_would_touch(harness)
    make(harness)

    await _assert_the_download_lands_in_the_library(harness)


@pytest.mark.parametrize("raising", _ROOT_QUESTIONS)
async def test_where_a_question_about_retrodeck_s_roots_raises_a_game_still_downloads(harness, monkeypatch, raising):
    _seed_what_a_press_would_touch(harness)
    seed_es_systems(harness)
    monkeypatch.setattr(RetroDeck, raising, _raises)

    await _assert_the_download_lands_in_the_library(harness)


@pytest.mark.parametrize("raising", _ROOT_QUESTIONS)
@pytest.mark.parametrize("press", _FOLDER_PRESSES)
async def test_where_a_question_about_retrodeck_s_roots_raises_the_press_is_refused(
    harness, monkeypatch, press, raising
):
    # A healthy RetroDECK whose question fails: nothing establishes its
    # folders, so every press is refused as under a finding.
    on_disk = _seed_what_a_press_would_touch(harness)
    seed_es_systems(harness)
    monkeypatch.setattr(RetroDeck, raising, _raises)
    before = sorted(os.walk(harness.retrodeck_home))

    result = await _PRESSES[press](harness)

    assert result["success"] is False
    assert result["reason"] == "retrodeck_unanswered"
    assert result["message"] == _UNANSWERED
    assert sorted(os.walk(harness.retrodeck_home)) == before
    assert all(os.path.exists(path) for path in on_disk)


@pytest.mark.parametrize("press", _FOLDER_PRESSES)
async def test_where_detecting_the_sources_raises_the_press_is_refused_never_as_not_installed(harness, press):
    on_disk = _seed_what_a_press_would_touch(harness)
    seed_es_systems(harness)
    _detection_raises(harness)
    before = sorted(os.walk(harness.retrodeck_home))

    result = await _PRESSES[press](harness)

    assert result["success"] is False
    assert result["reason"] == "retrodeck_unanswered"
    assert result["message"] == _UNANSWERED
    assert sorted(os.walk(harness.retrodeck_home)) == before
    assert all(os.path.exists(path) for path in on_disk)


async def test_where_detecting_the_sources_raises_a_game_still_downloads(harness):
    _seed_what_a_press_would_touch(harness)
    seed_es_systems(harness)
    _detection_raises(harness)

    await _assert_the_download_lands_in_the_library(harness)


@pytest.mark.parametrize("raising", [*_ROOT_QUESTIONS, "detection"])
async def test_switched_off_a_game_still_downloads_where_a_question_raises(harness, monkeypatch, raising):
    _seed_what_a_press_would_touch(harness)
    seed_es_systems(harness)
    harness.settings["emulator_sources_off"] = ["retrodeck"]
    if raising == "detection":
        _detection_raises(harness)
    else:
        monkeypatch.setattr(RetroDeck, raising, _raises)

    await _assert_the_download_lands_in_the_library(harness)
    removal = await harness.endpoints.remove_rom(_ROM_ID)

    assert removal["message"] == _UNANSWERED


@pytest.mark.parametrize("raising", [*_ROOT_QUESTIONS, "rom_location"])
async def test_where_a_question_raises_check_against_server_says_so(harness, monkeypatch, raising):
    # Its answer is a status rather than a success flag, so it is not one of the presses above.
    _seed_what_a_press_would_touch(harness)
    seed_es_systems(harness)
    monkeypatch.setattr(RetroDeck, raising, _raises)

    result = await harness.endpoints.verify_existing_content(8, _other_copy(harness))

    assert result["status"] == "error"
    assert result["reason"] == "retrodeck_unanswered"
    assert result["message"] == _UNANSWERED


@pytest.mark.parametrize("raising", [*_ROOT_QUESTIONS, "detection"])
async def test_where_a_question_about_retrodeck_s_roots_raises_no_leftover_is_removed(harness, monkeypatch, raising):
    on_disk = _seed_what_a_press_would_touch(harness)
    seed_es_systems(harness)
    if raising == "detection":
        _detection_raises(harness)
    else:
        monkeypatch.setattr(RetroDeck, raising, _raises)

    harness.app.services.leftover_tmp_cleanup_service.cleanup_leftover_tmp_files()

    assert all(os.path.exists(path) for path in on_disk)


async def test_where_a_system_s_folder_question_raises_only_the_presses_that_ask_it_are_refused(harness, monkeypatch):
    # A system's own ROM folder is not one of the roots asked up front: its
    # raise refuses the presses that need that folder — an uninstall among
    # them, since that folder bounds the removal — and nothing else.
    on_disk = _seed_what_a_press_would_touch(harness)
    seed_es_systems(harness)
    monkeypatch.setattr(RetroDeck, "rom_location", _raises)

    asking = [
        await harness.endpoints.adopt_existing_rom(8, _other_copy(harness), None),
        await harness.endpoints.remove_rom(_ROM_ID),
    ]

    for result in asking:
        assert result["success"] is False
        assert result["reason"] == "retrodeck_unanswered"
        assert result["message"] == _UNANSWERED
    assert os.path.exists(on_disk[0])


_TWO_SYSTEMS_XML = """\
<?xml version="1.0"?>
<systemList>
  <system>
    <name>gba</name>
    <path>%ROMPATH%/gba</path>
    <extension>.gba .GBA .7z .7Z .zip .ZIP</extension>
    <command label="mGBA">%EMULATOR_RETROARCH% -L %CORE_RETROARCH%/mgba_libretro.so %ROM%</command>
  </system>
  <system>
    <name>snes</name>
    <path>%ROMPATH%/snes</path>
    <extension>.sfc .SFC .smc .SMC .7z .7Z .zip .ZIP</extension>
    <command label="Snes9x">%EMULATOR_RETROARCH% -L %CORE_RETROARCH%/snes9x_libretro.so %ROM%</command>
  </system>
</systemList>
"""


def _only_gba_raises(monkeypatch) -> None:
    asked = RetroDeck.rom_location

    def rom_location(self, system: str):
        if system == "gba":
            raise RuntimeError("the resolver failed")
        return asked(self, system)

    monkeypatch.setattr(RetroDeck, "rom_location", rom_location)


async def test_where_one_system_s_folder_question_raises_uninstall_all_goes_on_for_every_other_system(
    harness, monkeypatch
):
    seed_es_systems(harness, _TWO_SYSTEMS_XML)
    gba = _write(seed_install(harness, _ROM_ID))
    snes = _write(seed_install(harness, _ROM_ID + 1, system="snes", platform_slug="snes", file_name="game.sfc"))
    _only_gba_raises(monkeypatch)

    result = await harness.endpoints.uninstall_all_roms()

    assert result["success"] is False
    assert result["removed_count"] == 1
    assert result["errors"] == [{"rom_id": str(_ROM_ID), "error": _UNANSWERED}]
    assert os.path.exists(gba)
    assert not os.path.exists(snes)
    with harness.uow_factory() as uow:
        assert uow.rom_installs.get(_ROM_ID) is not None
        assert uow.rom_installs.get(_ROM_ID + 1) is None


@pytest.mark.usefixtures("seeded_retrodeck")
async def test_an_uninstall_deletes_inside_the_rom_folder_the_resolver_names(harness):
    installed = _write(seed_install(harness, _ROM_ID))

    result = await harness.endpoints.remove_rom(_ROM_ID)

    assert result["success"] is True
    assert not os.path.exists(installed)


@pytest.mark.usefixtures("seeded_retrodeck")
async def test_an_uninstall_of_a_path_outside_that_rom_folder_is_refused(harness):
    # The record points outside the folder ES-DE's settings name, so nothing
    # bounds the deletion: it is refused and the file stays.
    seed_rom(harness, _ROM_ID, platform_slug="gba")
    outside = _write(os.path.join(str(harness.tmp_path), "elsewhere", "gba", "game.gba"))
    with harness.uow_factory() as uow:
        uow.rom_installs.save(
            RomInstall.mark_installed(
                rom_id=_ROM_ID,
                file_path=outside,
                rom_dir=None,
                platform_slug="gba",
                system="gba",
                installed_at="2026-01-01T00:00:00",
                origin=InstallOrigin.DOWNLOADED,
            )
        )

    result = await harness.endpoints.remove_rom(_ROM_ID)

    assert result["success"] is False
    assert result["reason"] == "uninstall_failed"
    assert os.path.exists(outside)


async def test_without_retrodeck_an_uninstall_is_refused_and_says_why(harness):
    installed = _write(seed_install(harness, _ROM_ID))

    result = await harness.endpoints.remove_rom(_ROM_ID)

    assert result["success"] is False
    assert result["reason"] == "retrodeck_not_installed"
    assert result["message"] == "Uninstalling needs RetroDECK, which is not installed."
    assert os.path.exists(installed)


async def test_while_retrodeck_s_folder_is_missing_a_game_still_downloads_into_the_library(harness):
    # An SD card that is out: the download needs none of RetroDECK's folders,
    # and creates nothing where RetroDECK's folder belongs.
    seed_es_systems(harness)
    _seed_what_a_press_would_touch(harness)
    shutil.rmtree(harness.retrodeck_home)

    await _assert_the_download_lands_in_the_library(harness)

    assert not os.path.exists(harness.retrodeck_home)


def _point_retrodeck_at(harness, home: str) -> None:
    """Rewrite RetroDECK's settings as a move of its home leaves them, and ES-DE's ROM folder under it.

    RetroDECK 0.10.10b's move tool keeps every ``paths`` key: it sets the moved
    folder's variable and writes back each key the file already holds
    (``conf_write``, libexec/other_functions.sh:192; the move in
    libexec/dialogs.sh:96 and libexec/api_data_processing.sh:924). So the home,
    the BIOS folder and the saves folder are all named, under the new home.
    """
    os.makedirs(os.path.join(home, "roms"), exist_ok=True)
    paths = {
        "rd_home_path": home,
        "bios_path": os.path.join(home, "bios"),
        "saves_path": os.path.join(home, "saves"),
    }
    with open(_retrodeck_marker_path(harness), "w") as f:
        json.dump({"paths": paths}, f)
    settings = os.path.join(
        str(harness.tmp_path), "home", ".var", "app", "net.retrodeck.retrodeck", "config", "ES-DE", "settings"
    )
    with open(os.path.join(settings, "es_settings.xml"), "w") as f:
        f.write(f'<string name="ROMDirectory" value="{os.path.join(home, "roms")}" />\n')


async def test_after_retrodeck_s_home_moves_the_move_code_keeps_its_records_right(harness):
    seed_es_systems(harness)
    old_home = os.path.realpath(os.path.join(str(harness.tmp_path), "A", "retrodeck"))
    new_home = os.path.realpath(os.path.join(str(harness.tmp_path), "B", "retrodeck"))
    _point_retrodeck_at(harness, old_home)
    old_rom = _write(os.path.join(old_home, "roms", "gba", "game.gba"))
    seed_rom(harness, _ROM_ID, platform_slug="gba")
    with harness.uow_factory() as uow:
        uow.rom_installs.save(
            RomInstall.mark_installed(
                rom_id=_ROM_ID,
                file_path=old_rom,
                rom_dir=None,
                platform_slug="gba",
                system="gba",
                installed_at="2026-01-01T00:00:00",
                origin=InstallOrigin.DOWNLOADED,
            )
        )
    migration = harness.app.services.migration_service
    migration.detect_retrodeck_path_change()

    _point_retrodeck_at(harness, new_home)
    migration.detect_retrodeck_path_change()
    result = await harness.endpoints.migrate_retrodeck_files(None)

    new_rom = os.path.join(new_home, "roms", "gba", "game.gba")
    assert result["success"] is True
    assert result["roms_moved"] == 1
    assert os.path.exists(new_rom)
    with harness.uow_factory() as uow:
        assert uow.rom_installs.get(_ROM_ID).file_path == new_rom
        assert uow.kv_config.get("retrodeck_home_path") == new_home


@pytest.mark.parametrize("raising", [*_ROOT_QUESTIONS, "detection"])
async def test_where_a_question_about_retrodeck_s_roots_raises_no_move_is_seen(harness, monkeypatch, raising):
    seed_es_systems(harness)
    recorded = os.path.realpath(os.path.join(str(harness.tmp_path), "A", "retrodeck"))
    with harness.uow_factory() as uow:
        uow.kv_config.set("retrodeck_home_path", recorded)
    if raising == "detection":
        _detection_raises(harness)
    else:
        monkeypatch.setattr(RetroDeck, raising, _raises)

    harness.app.services.migration_service.detect_retrodeck_path_change()

    with harness.uow_factory() as uow:
        assert uow.kv_config.get("retrodeck_home_path") == recorded
        assert uow.kv_config.get("retrodeck_home_path_previous") is None


@pytest.mark.parametrize(("code", "make"), _FINDINGS)
async def test_under_the_finding_no_move_is_seen(harness, code, make):
    # The resolver's home is then its default, which says nothing about where
    # RetroDECK went.
    seed_es_systems(harness)
    recorded = os.path.realpath(os.path.join(str(harness.tmp_path), "A", "retrodeck"))
    with harness.uow_factory() as uow:
        uow.kv_config.set("retrodeck_home_path", recorded)
    os.makedirs(harness.retrodeck_home, exist_ok=True)
    make(harness)

    harness.app.services.migration_service.detect_retrodeck_path_change()

    with harness.uow_factory() as uow:
        assert uow.kv_config.get("retrodeck_home_path") == recorded
        assert uow.kv_config.get("retrodeck_home_path_previous") is None


def _seed_pending_move(harness) -> tuple[str, list[str]]:
    """A move RetroDECK made and nobody migrated yet: a game and a save left under the old home.

    Answers the old home, and the paths of what lies under it, which a refused press must leave.
    """
    old_home = os.path.realpath(os.path.join(str(harness.tmp_path), "A", "retrodeck"))
    old_rom = _write(os.path.join(old_home, "roms", "gba", "game.gba"))
    old_save = _write(os.path.join(old_home, "saves", "gba", "game.srm"))
    seed_rom(harness, _ROM_ID, platform_slug="gba")
    with harness.uow_factory() as uow:
        uow.rom_installs.save(
            RomInstall.mark_installed(
                rom_id=_ROM_ID,
                file_path=old_rom,
                rom_dir=None,
                platform_slug="gba",
                system="gba",
                installed_at="2026-01-01T00:00:00",
                origin=InstallOrigin.DOWNLOADED,
            )
        )
        uow.kv_config.set("retrodeck_home_path", harness.retrodeck_home)
        uow.kv_config.set("retrodeck_home_path_previous", old_home)
    return old_home, [old_rom, old_save]


def _assert_nothing_moved(harness, old_home: str, left: list[str]) -> None:
    assert all(os.path.exists(path) for path in left)
    with harness.uow_factory() as uow:
        assert uow.rom_installs.get(_ROM_ID).file_path == left[0]
        assert uow.kv_config.get("retrodeck_home_path_previous") == old_home


@pytest.mark.parametrize(("code", "make"), _FINDINGS)
async def test_under_the_finding_the_migrate_press_is_refused_before_anything_moves(harness, code, make):
    old_home, left = _seed_pending_move(harness)
    make(harness)

    result = await harness.endpoints.migrate_retrodeck_files(None)

    _assert_refused_for(result, code)
    _assert_nothing_moved(harness, old_home, left)


@pytest.mark.parametrize("raising", [*_ROOT_QUESTIONS, "detection"])
async def test_where_a_question_about_retrodeck_s_roots_raises_the_migrate_press_is_refused(
    harness, monkeypatch, raising
):
    old_home, left = _seed_pending_move(harness)
    seed_es_systems(harness)
    if raising == "detection":
        _detection_raises(harness)
    else:
        monkeypatch.setattr(RetroDeck, raising, _raises)

    result = await harness.endpoints.migrate_retrodeck_files(None)

    assert result["success"] is False
    assert result["reason"] == "retrodeck_unanswered"
    assert result["message"] == _UNANSWERED
    _assert_nothing_moved(harness, old_home, left)


async def test_without_retrodeck_the_migrate_press_is_refused_and_says_why(harness):
    old_home, left = _seed_pending_move(harness)

    result = await harness.endpoints.migrate_retrodeck_files(None)

    assert result["success"] is False
    assert result["reason"] == "retrodeck_not_installed"
    assert result["message"] == "Moving needs RetroDECK, which is not installed."
    _assert_nothing_moved(harness, old_home, left)


def _unset(harness, key: str) -> None:
    """Take *key* out of ``retrodeck.json``'s ``paths``, as a settings file that does not name that folder."""
    marker = _retrodeck_marker_path(harness)
    with open(marker) as f:
        data = json.load(f)
    del data["paths"][key]
    with open(marker, "w") as f:
        json.dump(data, f)


async def test_with_the_bios_key_unset_nothing_of_tenders_reaches_the_bios_folder_and_the_rom_folder_stays_usable(
    harness,
):
    # The BIOS folder the resolver only assumed is used for nothing: a download
    # lands in Tender's firmware store, the older download in it stays where it
    # is and the delete names it. ES-DE's ROM folder, read from its own
    # settings, still is used.
    installed, leftover, bios, bios_leftover = _seed_what_a_press_would_touch(harness)
    seed_es_systems(harness)
    _unset(harness, "bios_path")
    before = sorted(os.walk(os.path.join(harness.retrodeck_home, "bios")))

    bios_presses = {name: await _PRESSES[name](harness) for name in _BIOS_PRESSES}
    removed = await harness.endpoints.remove_rom(_ROM_ID)
    harness.app.services.leftover_tmp_cleanup_service.cleanup_leftover_tmp_files()

    for name, result in bios_presses.items():
        assert result["success"] is True, name
    assert [kept["place"] for kept in bios_presses["delete_platform_bios"]["kept"]] == [bios]
    assert sorted(os.walk(os.path.join(harness.retrodeck_home, "bios"))) == before
    assert os.path.exists(bios)
    assert os.path.exists(bios_leftover)
    assert removed["success"] is True
    assert not os.path.exists(installed)
    assert not os.path.exists(leftover)


@pytest.mark.parametrize(("code", "make"), _FINDINGS[:3])
async def test_under_a_marker_finding_a_game_is_still_removed_from_es_de_s_rom_folder(harness, code, make):
    # Each root by its own provenance — the marker's roots are
    # assumed, ES-DE's ROM folder was read.
    installed, leftover, bios, bios_leftover = _seed_what_a_press_would_touch(harness)
    make(harness)

    removed = await harness.endpoints.remove_rom(_ROM_ID)
    deleted = await harness.endpoints.delete_platform_bios("dc", "dc")
    harness.app.services.leftover_tmp_cleanup_service.cleanup_leftover_tmp_files()

    assert removed["success"] is True
    assert not os.path.exists(installed)
    assert not os.path.exists(leftover)
    assert [kept["place"] for kept in deleted["kept"]] == [bios]
    assert os.path.exists(bios)
    assert os.path.exists(bios_leftover)


async def test_where_the_saves_root_is_assumed_the_cleanup_refuses_at_its_start(harness):
    # Refused as a whole before anything is consumed, never midway where its
    # save inventory would ask the saves root.
    seed_es_systems(harness)
    _unset(harness, "saves_path")

    result = await harness.endpoints.start_prune({"confirmed": True})

    assert result["success"] is False
    _assert_refused_for(result, "roots-assumed")
    assert result["finding"]["data"] == {"path": _retrodeck_marker_path(harness), "roots": "saves"}
    assert result["source"] == "retrodeck"


async def test_a_settings_file_whose_version_alone_cannot_be_read_refuses_no_press(harness):
    installed, _leftover, _bios, _bios_leftover = _seed_what_a_press_would_touch(harness)
    seed_es_systems(harness)
    marker = _retrodeck_marker_path(harness)
    with open(marker) as f:
        data = json.load(f)
    data["version"] = 10
    with open(marker, "w") as f:
        json.dump(data, f)

    presses = {name: await press(harness) for name, press in _PRESSES.items()}

    for name, result in presses.items():
        assert result.get("reason") not in {"retrodeck_finding", "retrodeck_unanswered"}, (name, result)
    assert presses["remove_rom"]["success"] is True
    assert not os.path.exists(installed)
